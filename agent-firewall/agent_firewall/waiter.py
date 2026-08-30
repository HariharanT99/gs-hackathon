from __future__ import annotations

import asyncio
import inspect
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from agent_firewall.client import FirewallClient, FirewallClientError
from agent_firewall.config import get_settings
from agent_firewall.models import PendingStatus

logger = logging.getLogger(__name__)


def _invoke_tool(fn: Callable[..., Any], args: tuple, kwargs: dict[str, Any]) -> None:
    """Call a sync or async tool. Async tools run on a fresh loop in this thread."""
    result = fn(*args, **kwargs)
    if inspect.isawaitable(result):
        asyncio.run(result)


def start_approval_waiter(
    *,
    pending_id: int,
    timeout_seconds: int,
    fn: Callable[..., Any],
    args: tuple,
    kwargs: dict[str, Any],
    client: FirewallClient | None = None,
) -> None:
    """Poll until a decision; execute tool only on approve. Runs in a daemon thread."""

    def _run() -> None:
        fw = client or FirewallClient()
        settings = get_settings()
        deadline = time.monotonic() + max(timeout_seconds, 1) + 5
        try:
            while time.monotonic() < deadline:
                try:
                    row = fw.get_pending(pending_id)
                except FirewallClientError as exc:
                    logger.warning("Waiter poll failed for #%s: %s", pending_id, exc)
                    time.sleep(settings.poll_interval_seconds)
                    continue

                status = row.get("status")
                if status == PendingStatus.APPROVED.value:
                    error_message = None
                    try:
                        _invoke_tool(fn, args, kwargs)
                    except Exception as exc:  # noqa: BLE001 — capture for dashboard
                        error_message = str(exc)
                        logger.exception("Tool failed after approval #%s", pending_id)
                    try:
                        fw.mark_executed(pending_id, error_message=error_message)
                    except FirewallClientError as exc:
                        logger.error("Failed to mark executed #%s: %s", pending_id, exc)
                    return

                if status in {
                    PendingStatus.REJECTED.value,
                    PendingStatus.EXPIRED.value,
                    PendingStatus.EXECUTED.value,
                }:
                    return

                time.sleep(settings.poll_interval_seconds)
        except Exception:  # noqa: BLE001
            logger.exception("Waiter crashed for pending #%s", pending_id)

    thread = threading.Thread(
        target=_run,
        name=f"firewall-waiter-{pending_id}",
        daemon=True,
    )
    thread.start()
