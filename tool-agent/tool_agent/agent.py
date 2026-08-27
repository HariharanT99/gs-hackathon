from __future__ import annotations

import os
from typing import Any

from strands import Agent
from strands.models.litellm import LiteLLMModel

from tool_agent.config import AppConfig, resolve_litellm_model_id
from tool_agent.firewall import configure_firewall
from tool_agent.tools import get_tools

SYSTEM_PROMPT = (
    "You are a demo operations assistant for a banking back office. "
    "Use the provided tools to fulfill the user's request. "
    "Every tool is a stub: it only writes a log line and returns a demo result. "
    "Call tools instead of inventing side effects. "
    "Some tools are gated by Agent Firewall. If a tool says it needs human approval, "
    "tell the user to open the Agent Firewall dashboard, sign in, and approve or reject. "
    "If a tool is blocked by policy, explain that and do not retry it. "
    "When the request is done, summarize what was recorded or what is waiting on approval."
)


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


def tools_used_from_messages(messages: Any) -> list[str]:
    """Tool names invoked after the latest user message."""
    if not isinstance(messages, list):
        return []
    last_user = -1
    for index, message in enumerate(messages):
        if _message_role(message) == "user":
            last_user = index
    names: list[str] = []
    for message in messages[last_user + 1 :]:
        for block in _content_blocks(message):
            if not isinstance(block, dict):
                continue
            tool = block.get("toolUse") or block.get("tool_use")
            if isinstance(tool, dict):
                name = tool.get("name")
                if isinstance(name, str) and name:
                    names.append(name)
    return names


def run_prompt(agent: Agent, prompt: str, max_steps: int) -> Any:
    return agent(prompt, limits={"turns": max_steps})
