from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_NAMES = ("config.yaml", "config.example.yaml")
DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FIREWALL_URL = "http://127.0.0.1:8000"
DEFAULT_REQUESTED_BY = "tool-agent"


def huggingface_litellm_model_id(model_name: str, provider: str | None) -> str:
    """Build the LiteLLM model id for Hugging Face Inference Providers."""
    name = model_name.strip()
    if name.startswith("huggingface/"):
        return name
    if provider:
        return f"huggingface/{provider}/{name}"
    return f"huggingface/{name}"


def ollama_litellm_model_id(model_name: str) -> str:
    """Build the LiteLLM model id for a local Ollama model."""
    name = model_name.strip()
    if name.startswith("ollama/") or name.startswith("ollama_chat/"):
        return name
    # ollama_chat is better for tool-calling style chat completions.
    return f"ollama_chat/{name}"


def resolve_litellm_model_id(config: "AppConfig") -> str:
    if config.backend == "ollama":
        return ollama_litellm_model_id(config.model_name)
    return huggingface_litellm_model_id(config.model_name, config.provider)


@dataclass(frozen=True)
class AppConfig:
    backend: str
    token: str
    model_name: str
    provider: str | None
    ollama_base_url: str
    max_steps: int
    tool_log_path: Path
    config_path: Path
    firewall_url: str
    firewall_policy_path: Path
    requested_by: str


def _first_existing(candidates: list[Path]) -> Path | None:
    for path in candidates:
        if path.is_file():
            return path
    return None


def resolve_config_path(explicit: str | Path | None = None) -> Path:
    if explicit is not None:
        path = Path(explicit).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Config file not found: {path}")
        return path

    env_path = os.environ.get("TOOL_AGENT_CONFIG")
    if env_path:
        path = Path(env_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"TOOL_AGENT_CONFIG does not exist: {path}")
        return path

    cwd = Path.cwd()
    candidates = [cwd / name for name in DEFAULT_CONFIG_NAMES]
    candidates.extend(PACKAGE_ROOT / name for name in DEFAULT_CONFIG_NAMES)
    found = _first_existing(candidates)
    if found is None:
        raise FileNotFoundError(
            "No config.yaml found. Copy config.example.yaml to config.yaml "
            "and configure huggingface or ollama."
        )
    return found


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name) or {}
    if not isinstance(value, dict):
        raise ValueError(f"Config section '{name}' must be a mapping")
    return value


def _resolve_firewall_policy_path(raw: str | None, config_path: Path) -> Path:
    if raw:
        path = Path(raw)
        if not path.is_absolute():
            path = (config_path.parent / path).resolve()
        return path
    env_path = os.environ.get("FIREWALL_POLICY_PATH")
    if env_path:
        return Path(env_path).expanduser().resolve()
    sibling = (config_path.parent / "firewall.yaml").resolve()
    if sibling.is_file():
        return sibling
    return (PACKAGE_ROOT / "firewall.yaml").resolve()


def load_config(path: str | Path | None = None) -> AppConfig:
    config_path = resolve_config_path(path)
    with config_path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Config file must be a YAML mapping: {config_path}")

    backend = str(raw.get("backend") or os.environ.get("TOOL_AGENT_BACKEND") or "huggingface").strip().lower()
    if backend not in {"huggingface", "ollama"}:
        raise ValueError("backend must be 'huggingface' or 'ollama'")

    hf = _section(raw, "huggingface")
    ollama = _section(raw, "ollama")
    agent = _section(raw, "agent")
    logging_cfg = _section(raw, "logging")
    firewall_cfg = _section(raw, "firewall")

    if backend == "ollama":
        model_name = str(ollama.get("model_name") or "").strip()
        if not model_name:
            raise ValueError("ollama.model_name is required when backend is ollama")
        token = ""
        provider = None
        ollama_base_url = (
            os.environ.get("OLLAMA_HOST")
            or os.environ.get("OLLAMA_API_BASE")
            or str(ollama.get("base_url") or "")
            or DEFAULT_OLLAMA_BASE_URL
        ).strip().rstrip("/")
    else:
        model_name = str(hf.get("model_name") or "").strip()
        if not model_name:
            raise ValueError("huggingface.model_name is required in the config file")
        file_token = str(hf.get("token") or "").strip()
        token = (
            os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN") or file_token
        ).strip()
        provider = str(hf.get("provider") or "").strip() or None
        ollama_base_url = DEFAULT_OLLAMA_BASE_URL

    max_steps = int(agent.get("max_steps") or 8)
    if max_steps < 1:
        raise ValueError("agent.max_steps must be >= 1")

    log_path = Path(str(logging_cfg.get("tool_log_path") or "./logs/tool_calls.log"))
    if not log_path.is_absolute():
        log_path = (config_path.parent / log_path).resolve()

    firewall_url = (
        os.environ.get("FIREWALL_URL") or str(firewall_cfg.get("url") or "") or DEFAULT_FIREWALL_URL
    ).strip().rstrip("/")
    policy_raw = str(firewall_cfg.get("policy_path") or "").strip() or None
    requested_by = str(firewall_cfg.get("requested_by") or "").strip() or DEFAULT_REQUESTED_BY

    return AppConfig(
        backend=backend,
        token=token,
        model_name=model_name,
        provider=provider,
        ollama_base_url=ollama_base_url,
        max_steps=max_steps,
        tool_log_path=log_path,
        config_path=config_path,
        firewall_url=firewall_url,
        firewall_policy_path=_resolve_firewall_policy_path(policy_raw, config_path),
        requested_by=requested_by,
    )
