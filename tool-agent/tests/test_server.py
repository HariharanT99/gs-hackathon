from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tool_agent.config import load_config
from tool_agent.server import create_app


def _write_config(path: Path) -> Path:
    path.write_text(
        "\n".join(
            [
                "backend: huggingface",
                "huggingface:",
                '  token: "hf_test"',
                '  model_name: "org/demo-model"',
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


class _FakeAgent:
    def __init__(self) -> None:
        self.messages: list[dict] = []


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    cfg = load_config(_write_config(tmp_path / "config.yaml"))

    def fake_build_agent(config, *, quiet: bool = False):
        return _FakeAgent()

    def fake_run_prompt(agent, prompt, max_steps):
        agent.messages = [
            {"role": "user", "content": [{"text": prompt}]},
            {
                "role": "assistant",
                "content": [
                    {"toolUse": {"name": "send_payment"}},
                    {"text": f"echo:{prompt}"},
                ],
            },
        ]

        class Result:
            message = {"content": [{"text": f"echo:{prompt}"}]}

        return Result()

    monkeypatch.setattr("tool_agent.server.build_agent", fake_build_agent)
    monkeypatch.setattr("tool_agent.server.run_prompt", fake_run_prompt)
    return TestClient(create_app(cfg))


def test_health_and_info(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    info = client.get("/api/info").json()
    assert info["model"] == "huggingface/org/demo-model"
    assert info["backend"] == "huggingface"
    assert "send_payment" in info["tools"]


def test_chat_keeps_session_and_reports_tools(client: TestClient) -> None:
    first = client.post("/api/chat", json={"message": "Pay 500 to vendor_a"}).json()
    assert first["reply"] == "echo:Pay 500 to vendor_a"
    assert first["tools_used"] == ["send_payment"]
    assert first["session_id"]

    second = client.post(
        "/api/chat",
        json={"message": "again", "session_id": first["session_id"]},
    ).json()
    assert second["session_id"] == first["session_id"]


def test_chat_rejects_empty_message(client: TestClient) -> None:
    assert client.post("/api/chat", json={"message": ""}).status_code == 422


def test_reset_creates_fresh_session(client: TestClient) -> None:
    created = client.post("/api/chat", json={"message": "hello"}).json()
    reset = client.post("/api/chat/reset", json={"session_id": created["session_id"]}).json()
    assert reset["session_id"] == created["session_id"]
