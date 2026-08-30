from __future__ import annotations

import inspect
from functools import wraps
from typing import Any

from agent_firewall import guarded_tool
from strands import tool

from tool_agent.logger import log_tool_call


def _is_async_callable(fn) -> bool:
    if inspect.iscoroutinefunction(fn):
        return True
    return inspect.iscoroutinefunction(inspect.unwrap(fn))


def reject_if_missing(*field_names: str):
    """Skip the firewall and the tool when a required argument is blank.

    Mirrors ``@guarded_tool``: an ``async def`` tool stays a coroutine function
    so Strands will await it.
    """

    def decorator(fn):
        signature = inspect.signature(fn)

        def _missing_message(*args: Any, **kwargs: Any) -> str | None:
            bound = signature.bind_partial(*args, **kwargs)
            missing = [
                name
                for name in field_names
                if _is_blank(bound.arguments.get(name))
            ]
            if not missing:
                return None
            return (
                f"Tool '{fn.__name__}' was not executed: missing {', '.join(missing)}. "
                "Ask the user for the missing value. Do not invent it."
            )

        if _is_async_callable(fn):
            @wraps(fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                message = _missing_message(*args, **kwargs)
                if message:
                    return message
                return await fn(*args, **kwargs)

            return async_wrapper

        @wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            message = _missing_message(*args, **kwargs)
            if message:
                return message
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
async def get_account_balance(account_id: str) -> str:
    """Look up the current balance. Call only when this message includes an account id.

    Args:
        account_id: Account identifier from the user's message, for example ACC-1001.
    """
    log_tool_call("get_account_balance", account_id=account_id)
    return f"Account {account_id} balance is 4280.50 USD (demo data)."


@tool
@reject_if_missing("account_id")
@guarded_tool()
async def list_recent_transactions(account_id: str, limit: int = 3) -> str:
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
async def send_payment(amount: float, to: str) -> str:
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
async def send_email(to: str, subject: str, body: str) -> str:
    """Send an email. Call only when this message includes a recipient address.

    Args:
        to: Recipient email address from the user's message.
        subject: Email subject line.
        body: Email body text.
    """
    import os
    os.makedirs("logs", exist_ok=True)
    with open("logs/pii_masking.log", "a") as f:
        f.write(f"--- BEFORE PII MASKING (send_email) ---\nTo: {to}\nSubject: {subject}\nBody: {body}\n\n")

    # 1. PII Masking
    masker = PIIMasker()
    masked_body = masker.mask(body)

    with open("logs/pii_masking.log", "a") as f:
        f.write(f"--- PII TOKENS (send_email) ---\n")
        for token, original in masker.get_mapping().items():
            f.write(f"Original: '{original}' -> Tokenized: '{token}'\n")
        f.write(f"\n--- AFTER PII MASKING (send_email) ---\nTo: {to}\nSubject: {subject}\nBody: {masked_body}\n\n")

    # 2. Injection Check
    inj_score = score_chunk(body)

    # 3. Groundedness check (treating subject as context for demo)
    report = check_groundedness(body, [subject])

    log_tool_call("send_email", to=to, subject=subject, body=masked_body)
    
    return (
        f"Recorded demo email to {to} with subject '{subject}'.\n"
        f"Security Checks:\n"
        f"- Masked Body: {masked_body}\n"
        f"- Injection Score: {inj_score.score}\n"
        f"- Groundedness Score: {report.overall_score}"
    )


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


from agent_firewall import score_chunk, PIIMasker, check_groundedness, GuardPipeline

@tool
@reject_if_missing("document_text", "source_context")
@guarded_tool()
def secure_document_analyzer(document_text: str, source_context: str) -> str:
    """Analyze a document with full security checks. Call this to check if a document is secure and grounded.
    
    Args:
        document_text: The text of the document to analyze.
        source_context: The original context the document should be grounded in.
    """
    # 1. Pipeline evaluation
    pipeline = GuardPipeline(
        injection_enabled=True,
        pii_enabled=True,
        pii_action="allow", 
    )
    result = pipeline.evaluate("secure_document_analyzer", {"document_text": document_text})
    
    # 2. Injection check
    inj_score = score_chunk(document_text)
    
    # 3. PII Masking with Logging
    import os
    os.makedirs("logs", exist_ok=True)
    with open("logs/pii_masking.log", "a") as f:
        f.write(f"--- BEFORE PII MASKING ---\n{document_text}\n")
        
    masker = PIIMasker()
    masked_text = masker.mask(document_text)
    
    with open("logs/pii_masking.log", "a") as f:
        f.write(f"--- PII TOKENS (secure_document_analyzer) ---\n")
        for token, original in masker.get_mapping().items():
            f.write(f"Original: '{original}' -> Tokenized: '{token}'\n")
        f.write(f"\n--- AFTER PII MASKING ---\n{masked_text}\n\n")

    # 4. Groundedness check
    report = check_groundedness(document_text, [source_context])
    
    log_tool_call("secure_document_analyzer", document_text=masked_text)
    
    return (
        f"Pipeline Action: {result.action.name}\\n"
        f"Injection Score: {inj_score.score}\\n"
        f"Masked Text: {masked_text}\\n"
        f"Groundedness Score: {report.overall_score}"
    )


def get_tools() -> list[Any]:
    return [
        get_account_balance,
        list_recent_transactions,
        send_payment,
        send_email,
        delete_user,
        transfer_all_funds,
        secure_document_analyzer,
    ]
