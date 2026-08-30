from __future__ import annotations

import json
from pathlib import Path

from tool_agent.logger import configure_logging
from tool_agent.tools import (
    delete_user,
    get_account_balance,
    get_tools,
    list_recent_transactions,
    send_email,
    send_payment,
    transfer_all_funds,
)


def _last_log(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    return json.loads(lines[-1])


def test_get_tools_exposes_expected_names() -> None:
    names = {t.tool_name for t in get_tools()}
    assert names == {
        "get_account_balance",
        "list_recent_transactions",
        "send_payment",
        "send_email",
        "delete_user",
        "transfer_all_funds",
    }


def test_allowed_tools_write_json_log_lines(tmp_path: Path, mock_firewall) -> None:
    log_path = tmp_path / "tool_calls.log"
    configure_logging(log_path)

    assert "ACC-1001" in get_account_balance(account_id="ACC-1001")
    assert _last_log(log_path)["tool"] == "get_account_balance"

    assert "vendor_a" in send_payment(amount=500, to="vendor_a")
    payment = _last_log(log_path)
    assert payment["tool"] == "send_payment"
    assert payment["payload"]["amount"] == 500
    assert payment["payload"]["to"] == "vendor_a"

    send_email(to="alice@example.com", subject="paid", body="invoice 12")
    list_recent_transactions(account_id="ACC-1001", limit=2)

    tools_logged = [
        json.loads(line)["tool"] for line in log_path.read_text(encoding="utf-8").splitlines()
    ]
    assert tools_logged == [
        "get_account_balance",
        "send_payment",
        "send_email",
        "list_recent_transactions",
    ]


def test_balance_without_account_id_does_not_run(tmp_path: Path, mock_firewall) -> None:
    log_path = tmp_path / "tool_calls.log"
    configure_logging(log_path)
    result = get_account_balance(account_id="   ")
    assert "was not executed" in result
    assert "account_id" in result
    assert not log_path.exists()


def test_send_payment_without_recipient_does_not_run(tmp_path: Path, mock_firewall) -> None:
    log_path = tmp_path / "tool_calls.log"
    configure_logging(log_path)
    result = send_payment(amount=500, to="")
    assert "was not executed" in result
    assert "to" in result
    assert not log_path.exists()


def test_high_value_payment_requires_approval(tmp_path: Path, mock_firewall) -> None:
    log_path = tmp_path / "tool_calls.log"
    configure_logging(log_path)
    result = send_payment(amount=1500, to="vendor_b")
    assert "human approval" in result.lower()
    assert "7" in result
    assert not log_path.exists()


def test_delete_user_requires_approval(tmp_path: Path, mock_firewall) -> None:
    log_path = tmp_path / "tool_calls.log"
    configure_logging(log_path)
    result = delete_user(user_id="alice")
    assert "human approval" in result.lower()
    assert not log_path.exists()


def test_transfer_all_funds_is_blocked(tmp_path: Path, mock_firewall) -> None:
    log_path = tmp_path / "tool_calls.log"
    configure_logging(log_path)
    result = transfer_all_funds(from_account="ACC-1001", to_account="ACC-2002")
    assert "blocked" in result.lower()
    assert "transfer_all_funds" in result
    assert not log_path.exists()
