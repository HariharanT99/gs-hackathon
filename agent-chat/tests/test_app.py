from fastapi.testclient import TestClient

from agent_chat.app import create_app


def test_window_renders_agent_url() -> None:
    client = TestClient(create_app("http://127.0.0.1:8765"))
    page = client.get("/")
    assert page.status_code == 200
    assert "Agent Chat" in page.text
    assert "http://127.0.0.1:8765" in page.text
    assert "Sign in to chat" in page.text
    assert 'id="logout"' in page.text
    assert "hariharant" in page.text


def test_health() -> None:
    client = TestClient(create_app("http://example:9"))
    assert client.get("/health").json() == {
        "status": "ok",
        "agent_url": "http://example:9",
    }
