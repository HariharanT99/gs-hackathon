from __future__ import annotations

import os
from typing import Any

from strands import Agent
from strands.models.litellm import LiteLLMModel

from tool_agent.config import AppConfig, resolve_litellm_model_id
from tool_agent.firewall import configure_firewall
from tool_agent.tools import get_tools

SYSTEM_PROMPT = """You are a banking back-office assistant. You answer by calling tools, then quoting the tool result. Tools return demo data — that returned string is the answer.

When to call a tool
- get_account_balance: the user asks for a balance AND gives an account id in this message (example: ACC-1001).
- list_recent_transactions: the user asks for transactions AND gives an account id in this message.
- send_payment: the user wants to pay or send money AND gives BOTH an amount AND a recipient (name or vendor) in this message.
- send_email: the user wants an email AND gives a recipient address in this message.
- delete_user: the user wants to delete a user AND gives a user id in this message.
- transfer_all_funds: the user wants to move all funds AND gives BOTH from and to account ids in this message.

Do not call a tool when an argument is missing
- "send $500" or "pay 500" with no recipient: ask who to pay. Do not call send_payment.
- Balance or transactions with no account id: ask for the account id. Do not call the lookup tool.
- Never invent, guess, or reuse an account, recipient, vendor, email, or user id from an earlier turn unless the user named it again in this message.
- Never leave a required tool argument empty.

After a tool returns
- Quote the tool's return text. That is the answer the user should see.
- Never say the result is already displayed, already shown, already received, or that the request was noted.
- If the user asks the same question again, call the tool again and quote the new result.

Human approval
- If THIS tool result says it needs human approval, tell the user to open the Agent Firewall dashboard, sign in, and approve or reject the single request named in that result.
- Mention only that one request id. Do not list, number, or recall other pending requests. You cannot know whether older requests were approved or rejected — the dashboard is the source of truth.
- Do not invent request numbers. Do not retry the tool.

Policy blocks
- If a tool is blocked, explain it briefly. Do not retry.

Style
- Be brief. No role-play. No fake UI text.

Examples
- User: "What is the balance for ACC-1001?" → call get_account_balance(account_id="ACC-1001"), then reply with the returned balance text.
- User: "send 500$" → do not call any tool. Ask who should receive 500 USD.
- User: "Pay 1500 to vendor_b" → call send_payment(amount=1500, to="vendor_b"). If the result needs approval, mention only that one request and the dashboard.
"""


def build_agent(config: AppConfig, *, quiet: bool = False) -> Agent:
    configure_firewall(
        url=config.firewall_url,
        policy_path=config.firewall_policy_path,
        requested_by=config.requested_by,
    )

    client_args: dict[str, Any] = {}
    if config.backend == "ollama":
        client_args["api_base"] = config.ollama_base_url
    else:
        if config.token:
            os.environ.setdefault("HF_TOKEN", config.token)
            client_args["api_key"] = config.token

    model = LiteLLMModel(
        client_args=client_args or None,
        model_id=resolve_litellm_model_id(config),
    )
    kwargs: dict[str, Any] = {}
    if quiet:
        kwargs["callback_handler"] = None
    return Agent(
        model=model,
        tools=get_tools(),
        system_prompt=SYSTEM_PROMPT,
        **kwargs,
    )


def _content_blocks(value: Any) -> list[Any]:
    if isinstance(value, dict):
        content = value.get("content")
    else:
        content = getattr(value, "content", None)
    return content if isinstance(content, list) else []


def result_to_text(result: Any) -> str:
    """Turn a Strands AgentResult (or similar) into plain reply text."""
    if result is None:
        return ""
    message = getattr(result, "message", None)
    texts: list[str] = []
    for block in _content_blocks(message):
        if isinstance(block, dict) and isinstance(block.get("text"), str):
            texts.append(block["text"])
    if texts:
        return "\n".join(texts).strip()
    text = getattr(result, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    return str(result).strip()


def _message_role(message: Any) -> str | None:
    if isinstance(message, dict):
        role = message.get("role")
    else:
        role = getattr(message, "role", None)
    return role if isinstance(role, str) else None


def _is_human_user_message(message: Any) -> bool:
    """True for a typed user prompt, not a tool-result message (also role=user)."""
    if _message_role(message) != "user":
        return False
    for block in _content_blocks(message):
        if not isinstance(block, dict):
            continue
        if block.get("toolResult") or block.get("tool_result"):
            continue
        text = block.get("text")
        if isinstance(text, str) and text.strip():
            return True
    return False


def _after_last_human_turn(messages: list[Any]) -> list[Any]:
    last_human = -1
    for index, message in enumerate(messages):
        if _is_human_user_message(message):
            last_human = index
    return messages[last_human + 1 :]


def _tool_result_texts(result: dict[str, Any]) -> list[str]:
    content = result.get("content")
    texts: list[str] = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    texts.append(text.strip())
            elif isinstance(item, str) and item.strip():
                texts.append(item.strip())
    elif isinstance(content, str) and content.strip():
        texts.append(content.strip())
    return texts


def tool_results_from_messages(messages: Any) -> list[str]:
    """Tool return texts after the latest human message."""
    if not isinstance(messages, list):
        return []
    texts: list[str] = []
    for message in _after_last_human_turn(messages):
        for block in _content_blocks(message):
            if not isinstance(block, dict):
                continue
            result = block.get("toolResult") or block.get("tool_result")
            if isinstance(result, dict):
                texts.extend(_tool_result_texts(result))
    return texts


def tools_used_from_messages(messages: Any) -> list[str]:
    """Tool names invoked after the latest human message."""
    if not isinstance(messages, list):
        return []
    names: list[str] = []
    for message in _after_last_human_turn(messages):
        for block in _content_blocks(message):
            if not isinstance(block, dict):
                continue
            tool = block.get("toolUse") or block.get("tool_use")
            if isinstance(tool, dict):
                name = tool.get("name")
                if isinstance(name, str) and name:
                    names.append(name)
    return names


def reply_from_turn(result: Any, messages: Any) -> str:
    """Prefer the tool return when the model called a tool but did not quote it.

    Small local models often emit a canned follow-up in the same turn as the
    tool call (or after it) and never repeat the tool string. The chat window
    should still show that string — it is the answer.
    """
    model_text = result_to_text(result)
    results = tool_results_from_messages(messages)
    if not results:
        return model_text
    if model_text and any(item in model_text for item in results):
        return model_text
    return "\n".join(results)


def run_prompt(agent: Agent, prompt: str, max_steps: int) -> Any:
    return agent(prompt, limits={"turns": max_steps})
