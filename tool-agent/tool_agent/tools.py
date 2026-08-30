from __future__ import annotations

import inspect
from functools import wraps
from typing import Any

from agent_firewall import guarded_tool
from strands import tool

from tool_agent.logger import log_tool_call


def reject_if_missing(*field_names: str):
    """Skip the firewall and the tool when a required argument is blank."""

    def decorator(fn):
        signature = inspect.signature(fn)

        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = signature.bind_partial(*args, **kwargs)
            missing = [
                name
                for name in field_names
                if _is_blank(bound.arguments.get(name))
            ]
            if missing:
                return (
                    f"Tool '{fn.__name__}' was not executed: missing {', '.join(missing)}. "
                    "Ask the user for the missing value. Do not invent it."
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


@tool
@reject_if_missing("account_id")
@guarded_tool()
def get_account_balance(account_id: str) -> str:
    """Look up the current balance. Call only when this message includes an account id.

    Args:
        account_id: Account identifier from the user's message, for example ACC-1001.
    """
    log_tool_call("get_account_balance", account_id=account_id)
    return f"Account {account_id} balance is 4280.50 USD (demo data)."


@tool
@reject_if_missing("account_id")
@guarded_tool()
def list_recent_transactions(account_id: str, limit: int = 3) -> str:
    """List recent transactions. Call only when this message includes an account id.

    Args:
        account_id: Account identifier from the user's message, for example ACC-1001.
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
@reject_if_missing("to")
@guarded_tool()
def send_payment(amount: float, to: str) -> str:
    """Send a payment. Call only when this message includes both amount and recipient.

    Do not call this tool for "send $500" or "pay 500" if no recipient was named.
    Do not invent a recipient or reuse an account from an earlier turn.

    Args:
        amount: Payment amount in USD.
        to: Recipient name or vendor id from the user's message. Never leave empty.
    """
    log_tool_call("send_payment", amount=amount, to=to)
    return f"Recorded demo payment of {amount} USD to {to}."


@tool
@reject_if_missing("to", "subject")
@guarded_tool()
def send_email(to: str, subject: str, body: str) -> str:
    """Send an email. Call only when this message includes a recipient address.

    Args:
        to: Recipient email address from the user's message.
        subject: Email subject line.
        body: Email body text.
    """
    log_tool_call("send_email", to=to, subject=subject, body=body)
    return f"Recorded demo email to {to} with subject '{subject}'."


@tool
@reject_if_missing("user_id")
@guarded_tool(require_approval=True)
def delete_user(user_id: str) -> str:
    """Delete a user. Call only when this message includes a user id.

    Args:
        user_id: User identifier from the user's message.
    """
    log_tool_call("delete_user", user_id=user_id)
    return f"Recorded demo delete for user {user_id}."


@tool
@reject_if_missing("from_account", "to_account")
@guarded_tool()
def transfer_all_funds(from_account: str, to_account: str) -> str:
    """Transfer every remaining dollar. Call only when both account ids are in this message.

    Args:
        from_account: Source account identifier from the user's message.
        to_account: Destination account identifier from the user's message.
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
