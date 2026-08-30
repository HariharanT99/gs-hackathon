from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tool_agent.auth import demo_password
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


def _login(client: TestClient, username: str = "hariharant") -> dict[str, str]:
    res = client.post("/api/auth/login", json={"username": username, "password": demo_password(username)})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_health_and_info(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    info = client.get("/api/info").json()
    assert info["model"] == "huggingface/org/demo-model"
    assert info["backend"] == "huggingface"
    assert "send_payment" in info["tools"]
    assert info["users"] == ["hariharant", "nazur", "sam"]


def test_login_and_me(client: TestClient) -> None:
    bad = client.post("/api/auth/login", json={"username": "sam", "password": "nope"})
    assert bad.status_code == 401
    headers = _login(client, "nazur")
    assert client.get("/api/auth/me", headers=headers).json() == {"username": "nazur"}
    client.post("/api/auth/logout", headers=headers)
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_chat_requires_login(client: TestClient) -> None:
    assert client.post("/api/chat", json={"message": "hello"}).status_code == 401


def test_chat_keeps_session_and_reports_tools(client: TestClient) -> None:
    headers = _login(client)
    first = client.post("/api/chat", json={"message": "Pay 500 to vendor_a"}, headers=headers).json()
    assert first["reply"] == "echo:Pay 500 to vendor_a"
    assert first["tools_used"] == ["send_payment"]
    assert first["session_id"]

    second = client.post(
        "/api/chat",
        json={"message": "again", "session_id": first["session_id"]},
        headers=headers,
    ).json()
    assert second["session_id"] == first["session_id"]


def test_chat_sets_requested_by_username(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    monkeypatch.setattr("tool_agent.server.set_current_user", seen.append)
    headers = _login(client, "sam")
    client.post("/api/chat", json={"message": "hello"}, headers=headers)
    assert seen == ["sam"]


def test_chat_rejects_empty_message(client: TestClient) -> None:
    headers = _login(client)
    assert client.post("/api/chat", json={"message": ""}, headers=headers).status_code == 422


def test_reset_creates_fresh_session(client: TestClient) -> None:
    headers = _login(client)
    created = client.post("/api/chat", json={"message": "hello"}, headers=headers).json()
    reset = client.post(
        "/api/chat/reset",
        json={"session_id": created["session_id"]},
        headers=headers,
    ).json()
    assert reset["session_id"] == created["session_id"]
