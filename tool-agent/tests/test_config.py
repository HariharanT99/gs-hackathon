from __future__ import annotations

from pathlib import Path

import pytest

from tool_agent.config import (
    huggingface_litellm_model_id,
    load_config,
    ollama_litellm_model_id,
    resolve_litellm_model_id,
)


def _write_config(path: Path, token: str = "hf_test", model: str = "org/demo-model") -> Path:
    path.write_text(
        "\n".join(
            [
                "backend: huggingface",
                "huggingface:",
                f'  token: "{token}"',
                f'  model_name: "{model}"',
                '  provider: ""',
                "agent:",
                "  max_steps: 5",
                "logging:",
                '  tool_log_path: "./logs/tool_calls.log"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def test_load_config_reads_token_and_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGINGFACE_TOKEN", raising=False)
    monkeypatch.delenv("FIREWALL_URL", raising=False)
    monkeypatch.delenv("FIREWALL_POLICY_PATH", raising=False)
    monkeypatch.delenv("TOOL_AGENT_BACKEND", raising=False)
    cfg_path = _write_config(tmp_path / "config.yaml")
    config = load_config(cfg_path)
    assert config.backend == "huggingface"
    assert config.token == "hf_test"
    assert config.model_name == "org/demo-model"
    assert config.max_steps == 5
    assert config.tool_log_path == (tmp_path / "logs" / "tool_calls.log").resolve()
    assert config.firewall_url == "http://127.0.0.1:8000"
    assert config.requested_by == "tool-agent"
    assert config.firewall_policy_path.name == "firewall.yaml"


def test_hf_token_env_overrides_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HF_TOKEN", "hf_from_env")
    cfg_path = _write_config(tmp_path / "config.yaml", token="hf_file")
    config = load_config(cfg_path)
    assert config.token == "hf_from_env"


def test_huggingface_litellm_model_id() -> None:
    assert huggingface_litellm_model_id("Qwen/Qwen2.5-72B-Instruct", None) == (
        "huggingface/Qwen/Qwen2.5-72B-Instruct"
    )
    assert huggingface_litellm_model_id("Qwen/Qwen2.5-72B-Instruct", "together") == (
        "huggingface/together/Qwen/Qwen2.5-72B-Instruct"
    )
    assert (
        huggingface_litellm_model_id("huggingface/meta-llama/Llama-3.3-70B-Instruct", None)
        == "huggingface/meta-llama/Llama-3.3-70B-Instruct"
    )


def test_ollama_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TOOL_AGENT_BACKEND", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    path = tmp_path / "config.yaml"
    path.write_text(
        "\n".join(
            [
                "backend: ollama",
                "ollama:",
                '  model_name: "llama3.2"',
                '  base_url: "http://127.0.0.1:11434"',
                "agent:",
                "  max_steps: 4",
                "logging:",
                '  tool_log_path: "./logs/tool_calls.log"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.backend == "ollama"
    assert config.model_name == "llama3.2"
    assert config.token == ""
    assert config.ollama_base_url == "http://127.0.0.1:11434"
    assert resolve_litellm_model_id(config) == "ollama_chat/llama3.2"
    assert ollama_litellm_model_id("ollama/llama3.2") == "ollama/llama3.2"


def test_missing_model_name_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("huggingface:\n  token: x\n  model_name: ''\n", encoding="utf-8")
    with pytest.raises(ValueError, match="model_name"):
        load_config(path)
