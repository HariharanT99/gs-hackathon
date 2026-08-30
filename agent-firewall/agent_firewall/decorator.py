from __future__ import annotations

import inspect
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import wraps
from typing import Any, TypeVar

from agent_firewall.client import FirewallClient
from agent_firewall.config import get_settings
from agent_firewall.context import get_current_user
from agent_firewall.models import PolicyAction
from agent_firewall.policy_engine import PolicyEngine
from agent_firewall.waiter import start_approval_waiter

F = TypeVar("F", bound=Callable[..., Any])

logger = logging.getLogger(__name__)

_policy_engine: PolicyEngine | None = None
_guard_pipeline: Any = None  # lazy import to avoid circular imports


def _is_async_callable(fn: Callable[..., Any]) -> bool:
    """True if ``fn`` (or the function it wraps) is a coroutine function."""
    if inspect.iscoroutinefunction(fn):
        return True
    return inspect.iscoroutinefunction(inspect.unwrap(fn))


@dataclass(frozen=True)
class _GateResult:
    """Outcome of policy + guards before the real tool runs."""

    should_execute: bool
    response: Any = None


def _get_policy_engine() -> PolicyEngine:
    global _policy_engine
    if _policy_engine is None:
        settings = get_settings()
        _policy_engine = PolicyEngine(settings.policy_path)
    return _policy_engine


def _get_guard_pipeline():
    """Build or return the cached ``GuardPipeline`` from the policy YAML ``guards:`` section."""
    global _guard_pipeline
    if _guard_pipeline is None:
        from agent_firewall.guards.pipeline import GuardPipeline

        engine = _get_policy_engine()
        guards_config = engine.guards_config
        if guards_config:
            _guard_pipeline = GuardPipeline.from_policy_config(guards_config)
        else:
            # No guards configured — return a no-op pipeline.
            _guard_pipeline = GuardPipeline()
    return _guard_pipeline


def reload_policy() -> None:
    global _guard_pipeline
    _get_policy_engine().reload()
    _guard_pipeline = None  # Force rebuild on next call.


def guarded_tool(
    require_approval: bool | None = None,
    risk_level_hint: str | None = None,
    scan_injection: bool | None = None,
    scan_pii: bool | None = None,
) -> Callable[[F], F]:
    """
    Intercept tool calls and apply YAML policy (+ optional decorator override).

    Works with both ``def`` and ``async def`` tools. An async tool stays a
    coroutine function (``inspect.iscoroutinefunction`` remains True), so
    LangChain / CrewAI / FastAPI will ``await`` it as usual.

    Non-blocking on require_approval: returns a dashboard message immediately and
    executes the real tool in a background waiter after approve.

    Parameters
    ----------
    require_approval:
        Force HITL regardless of YAML policy.
    risk_level_hint:
        Override the risk level for this tool.
    scan_injection:
        Override the YAML ``guards.injection_detection.enabled`` setting for
        this specific tool.  ``True`` to force scanning, ``False`` to skip.
    scan_pii:
        Override the YAML ``guards.pii_policy.enabled`` setting for this
        specific tool.  ``True`` to force scanning, ``False`` to skip.
    """

    def decorator(fn: F) -> F:
        def gate(*args: Any, **kwargs: Any) -> _GateResult:
            engine = _get_policy_engine()
            # Prefer kwargs as payload (typical tool calling). Merge positional by name if needed.
            payload = dict(kwargs)
            decision = engine.evaluate(fn.__name__, payload)

            if require_approval is True:
                from agent_firewall.models import PolicyDecision

                decision = PolicyDecision(
                    action=PolicyAction.REQUIRE_APPROVAL,
                    risk_level=risk_level_hint or decision.risk_level or "high",
                    matched_rule=f"decorator-override:{decision.matched_rule}",
                    timeout_seconds=decision.timeout_seconds or 120,
                )

            # --- Run guard pipeline (injection + PII) ---
            guard_details: dict[str, Any] = {}
            try:
                pipeline = _get_guard_pipeline()

                # Apply per-decorator overrides.
                if scan_injection is not None:
                    pipeline.injection_enabled = scan_injection
                if scan_pii is not None:
                    pipeline.pii_enabled = scan_pii

                guard_result = pipeline.evaluate(fn.__name__, payload)
                guard_details = guard_result.guard_details

                # Guards can escalate the action but never downgrade it.
                if guard_result.action == PolicyAction.BLOCK and decision.action != PolicyAction.BLOCK:
                    from agent_firewall.models import PolicyDecision

                    decision = PolicyDecision(
                        action=PolicyAction.BLOCK,
                        risk_level="critical",
                        matched_rule=f"guard:{guard_result.reason}",
                        timeout_seconds=decision.timeout_seconds,
                    )
                elif (
                    guard_result.action == PolicyAction.REQUIRE_APPROVAL
                    and decision.action == PolicyAction.ALLOW
                ):
                    from agent_firewall.models import PolicyDecision

                    decision = PolicyDecision(
                        action=PolicyAction.REQUIRE_APPROVAL,
                        risk_level=risk_level_hint or "high",
                        matched_rule=f"guard:{guard_result.reason}",
                        timeout_seconds=decision.timeout_seconds or 120,
                    )
            except Exception:  # noqa: BLE001
                logger.warning("Guard pipeline error for %s — proceeding with policy only", fn.__name__, exc_info=True)

            client = FirewallClient()
            requested_by = get_current_user()

            # Merge guard scan details into the audit payload so the dashboard can show them.
            audit_extra: dict[str, Any] = {}
            if guard_details:
                audit_extra["guard_scan"] = guard_details

            if decision.action == PolicyAction.BLOCK:
                client.log_audit(
                    tool_name=fn.__name__,
                    payload={**payload, **audit_extra},
                    decision="auto_block",
                    requested_by=requested_by,
                    matched_rule=decision.matched_rule,
                )
                return _GateResult(
                    should_execute=False,
                    response=(
                        f"Blocked by Agent Firewall policy rule '{decision.matched_rule}'. "
                        f"Tool '{fn.__name__}' was not executed."
                    ),
                )

            if decision.action == PolicyAction.ALLOW:
                client.log_audit(
                    tool_name=fn.__name__,
                    payload={**payload, **audit_extra},
                    decision="auto_allow",
                    requested_by=requested_by,
                    matched_rule=decision.matched_rule,
                )
                return _GateResult(should_execute=True)

            # require_approval
            pending_id = client.create_pending(
                tool_name=fn.__name__,
                payload={**payload, **audit_extra},
                risk_level=risk_level_hint or decision.risk_level,
                matched_rule=decision.matched_rule,
                requested_by=requested_by,
                timeout_seconds=decision.timeout_seconds or 120,
            )
            start_approval_waiter(
                pending_id=pending_id,
                timeout_seconds=decision.timeout_seconds or 120,
                fn=fn,
                args=args,
                kwargs=kwargs,
                client=client,
            )
            settings = get_settings()
            return _GateResult(
                should_execute=False,
                response=(
                    f"This tool requires human approval. Request #{pending_id} was added to the "
                    f"Agent Firewall dashboard ({settings.firewall_url}). "
                    f"Sign in and approve or reject it there. "
                    f"Payload: {json.dumps(payload, default=str)}"
                ),
            )

        if _is_async_callable(fn):
            @wraps(fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                result = gate(*args, **kwargs)
                if not result.should_execute:
                    return result.response
                return await fn(*args, **kwargs)

            return async_wrapper  # type: ignore[return-value]

        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            result = gate(*args, **kwargs)
            if not result.should_execute:
                return result.response
            return fn(*args, **kwargs)

        return wrapper  # type: ignore[return-value]

    return decorator
