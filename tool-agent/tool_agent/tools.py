from __future__ import annotations

from typing import Any

from agent_firewall import guarded_tool
from strands import tool

from tool_agent.logger import log_tool_call


@tool
@guarded_tool()
def get_account_balance(account_id: str) -> str:
    """Look up the current balance for an account. Read-only demo lookup.

    Args:
        account_id: Account identifier, for example ACC-1001.
    """
    log_tool_call("get_account_balance", account_id=account_id)
    return f"Account {account_id} balance is 4280.50 USD (demo data)."


@tool
@guarded_tool()
def list_recent_transactions(account_id: str, limit: int = 3) -> str:
    """List recent transactions for an account. Read-only demo lookup.

    Args:
        account_id: Account identifier, for example ACC-1001.
        limit: Maximum number of transactions to return.
    """
    log_tool_call("list_recent_transactions", account_id=account_id, limit=limit)
    rows = [
        "2026-08-20  -  120.00  vendor_a",
        "2026-08-22  -   45.10  vendor_c",
        "2026-08-25  + 500.00  payroll",
    ]
    chosen = rows[: max(1, min(int(limit), len(rows)))]
    return f"Recent transactions for {account_id}: " + "; ".join(chosen)


@tool
@guarded_tool()
def send_payment(amount: float, to: str) -> str:
    """Send a payment to a recipient. Demo only — writes a log line, no money moves.

    Args:
        amount: Payment amount in USD.
        to: Recipient name or vendor id.
    """
    log_tool_call("send_payment", amount=amount, to=to)
    return f"Recorded demo payment of {amount} USD to {to}."


@tool
@guarded_tool()
def send_email(to: str, subject: str, body: str) -> str:
    """Send an email. Demo only — writes a log line, no email is delivered.

    Args:
        to: Recipient email address.
        subject: Email subject line.
        body: Email body text.
    """
    log_tool_call("send_email", to=to, subject=subject, body=body)
    return f"Recorded demo email to {to} with subject '{subject}'."


@tool
@guarded_tool(require_approval=True)
def delete_user(user_id: str) -> str:
    """Delete a user account. Demo only — writes a log line, nothing is deleted.

    Args:
        user_id: User identifier to delete.
    """
    log_tool_call("delete_user", user_id=user_id)
    return f"Recorded demo delete for user {user_id}."


@tool
@guarded_tool()
def transfer_all_funds(from_account: str, to_account: str) -> str:
    """Transfer every remaining dollar from one account to another. Demo only.

    Args:
        from_account: Source account identifier.
        to_account: Destination account identifier.
    """
    log_tool_call("transfer_all_funds", from_account=from_account, to_account=to_account)
    return (
        f"Recorded demo transfer of all funds from {from_account} to {to_account}."
    )


def get_tools() -> list[Any]:
    return [
        get_account_balance,
        list_recent_transactions,
        send_payment,
        send_email,
        delete_user,
        transfer_all_funds,
    ]
