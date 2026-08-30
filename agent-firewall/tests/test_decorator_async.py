"""Async (and sync) wrapping for @guarded_tool."""

from __future__ import annotations

import asyncio
import inspect
import time
from unittest.mock import MagicMock, patch

from agent_firewall.decorator import guarded_tool
from agent_firewall.guards.pipeline import GuardResult
from agent_firewall.models import PolicyAction, PolicyDecision
from agent_firewall.waiter import _invoke_tool, start_approval_waiter


def _allow() -> PolicyDecision:
    return PolicyDecision(
        action=PolicyAction.ALLOW,
        risk_level="low",
        matched_rule="test-allow",
        timeout_seconds=0,
    )


def _block() -> PolicyDecision:
    return PolicyDecision(
        action=PolicyAction.BLOCK,
        risk_level="high",
        matched_rule="test-block",
        timeout_seconds=0,
    )


def _approval() -> PolicyDecision:
    return PolicyDecision(
        action=PolicyAction.REQUIRE_APPROVAL,
        risk_level="high",
        matched_rule="test-approval",
        timeout_seconds=5,
    )


def _noop_pipeline() -> MagicMock:
    pipeline = MagicMock()
    pipeline.evaluate.return_value = GuardResult(action=PolicyAction.ALLOW, reason="ok")
    return pipeline


def _patch_firewall(decision: PolicyDecision):
    engine = MagicMock()
    engine.evaluate.return_value = decision
    engine.guards_config = {}
    return (
        patch("agent_firewall.decorator._get_policy_engine", return_value=engine),
        patch("agent_firewall.decorator._get_guard_pipeline", return_value=_noop_pipeline()),
        patch("agent_firewall.decorator.FirewallClient"),
    )


def test_async_tool_stays_a_coroutine_function():
    engine_p, pipe_p, client_p = _patch_firewall(_allow())
    with engine_p, pipe_p, client_p:

        @guarded_tool()
        async def fetch_balance(account_id: str) -> str:
            return f"balance:{account_id}"

        assert inspect.iscoroutinefunction(fetch_balance)
        assert asyncio.run(fetch_balance(account_id="acc-1")) == "balance:acc-1"


def test_async_tool_can_be_awaited_from_running_loop():
    engine_p, pipe_p, client_p = _patch_firewall(_allow())
    with engine_p, pipe_p, client_p:

        @guarded_tool()
        async def fetch_balance(account_id: str) -> str:
            await asyncio.sleep(0)
            return f"balance:{account_id}"

        async def _run() -> str:
            return await fetch_balance(account_id="acc-2")

        assert asyncio.run(_run()) == "balance:acc-2"


def test_sync_tool_stays_sync():
    engine_p, pipe_p, client_p = _patch_firewall(_allow())
    with engine_p, pipe_p, client_p:

        @guarded_tool()
        def send_payment(amount: float, to: str) -> str:
            return f"paid {amount} to {to}"

        assert not inspect.iscoroutinefunction(send_payment)
        assert send_payment(amount=10, to="vendor") == "paid 10 to vendor"


def test_async_tool_block_returns_message_not_coroutine_error():
    engine_p, pipe_p, client_p = _patch_firewall(_block())
    with engine_p, pipe_p, client_p:

        @guarded_tool()
        async def transfer_all_funds() -> str:
            return "should-not-run"

        result = asyncio.run(transfer_all_funds())
        assert "Blocked" in result
        assert "transfer_all_funds" in result


def test_async_tool_approval_returns_dashboard_message():
    engine_p, pipe_p, client_p = _patch_firewall(_approval())
    with engine_p, pipe_p, client_p as mock_client_cls:
        mock_client_cls.return_value.create_pending.return_value = 42

        @guarded_tool()
        async def delete_account(user_id: str) -> str:
            return "deleted"

        with patch("agent_firewall.decorator.start_approval_waiter") as waiter:
            result = asyncio.run(delete_account(user_id="u1"))

        assert "human approval" in result
        assert "#42" in result
        waiter.assert_called_once()
        assert waiter.call_args.kwargs["fn"].__name__ == "delete_account"


def test_invoke_tool_runs_async_function():
    seen: list[str] = []

    async def fetch(name: str) -> None:
        seen.append(name)

    _invoke_tool(fetch, (), {"name": "ok"})
    assert seen == ["ok"]


def test_waiter_executes_async_tool_after_approve():
    seen: list[str] = []

    async def fetch(name: str) -> None:
        seen.append(name)

    client = MagicMock()
    client.get_pending.return_value = {"status": "approved"}

    start_approval_waiter(
        pending_id=7,
        timeout_seconds=1,
        fn=fetch,
        args=(),
        kwargs={"name": "after-approve"},
        client=client,
    )
    deadline = time.monotonic() + 2
    while not seen and time.monotonic() < deadline:
        time.sleep(0.05)

    assert seen == ["after-approve"]
    client.mark_executed.assert_called_once_with(7, error_message=None)
