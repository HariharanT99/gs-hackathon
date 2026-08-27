from __future__ import annotations

import json
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

from agent_firewall.client import FirewallClient
from agent_firewall.config import get_settings
from agent_firewall.context import get_current_user
from agent_firewall.models import PolicyAction
from agent_firewall.policy_engine import PolicyEngine
from agent_firewall.waiter import start_approval_waiter

F = TypeVar("F", bound=Callable[..., Any])

_policy_engine: PolicyEngine | None = None


def _get_policy_engine() -> PolicyEngine:
    global _policy_engine
    if _policy_engine is None:
        settings = get_settings()
        _policy_engine = PolicyEngine(settings.policy_path)
    return _policy_engine


def reload_policy() -> None:
    _get_policy_engine().reload()


def guarded_tool(
    require_approval: bool | None = None,
    risk_level_hint: str | None = None,
) -> Callable[[F], F]:
    """
    Intercept tool calls and apply YAML policy (+ optional decorator override).

    Non-blocking on require_approval: returns a dashboard message immediately and
    executes the real tool in a background waiter after approve.
    """

    def decorator(fn: F) -> F:
        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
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

            client = FirewallClient()
            requested_by = get_current_user()

            if decision.action == PolicyAction.BLOCK:
                client.log_audit(
                    tool_name=fn.__name__,
                    payload=payload,
                    decision="auto_block",
                    requested_by=requested_by,
                    matched_rule=decision.matched_rule,
                )
                return (
                    f"Blocked by Agent Firewall policy rule '{decision.matched_rule}'. "
                    f"Tool '{fn.__name__}' was not executed."
                )

            if decision.action == PolicyAction.ALLOW:
                client.log_audit(
                    tool_name=fn.__name__,
                    payload=payload,
                    decision="auto_allow",
                    requested_by=requested_by,
                    matched_rule=decision.matched_rule,
                )
                return fn(*args, **kwargs)

            # require_approval
            pending_id = client.create_pending(
                tool_name=fn.__name__,
                payload=payload,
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
            return (
                f"This tool requires human approval. Request #{pending_id} was added to the "
                f"Agent Firewall dashboard ({settings.firewall_url}). "
                f"Sign in and approve or reject it there. "
                f"Payload: {json.dumps(payload, default=str)}"
            )

        return wrapper  # type: ignore[return-value]

    return decorator
