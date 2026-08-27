from __future__ import annotations

from pathlib import Path

import pytest

POLICY_PATH = Path(__file__).resolve().parent.parent / "firewall.yaml"


class _FakeFirewallClient:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def log_audit(self, **kwargs) -> None:
        return None

    def create_pending(self, **kwargs) -> int:
        return 7


@pytest.fixture
def mock_firewall(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("FIREWALL_POLICY_PATH", str(POLICY_PATH))
    monkeypatch.setenv("FIREWALL_URL", "http://127.0.0.1:8000")
    import agent_firewall.decorator as decorator

    decorator._policy_engine = None
    monkeypatch.setattr("agent_firewall.decorator.FirewallClient", _FakeFirewallClient)
    monkeypatch.setattr("agent_firewall.decorator.start_approval_waiter", lambda **kwargs: None)
    from agent_firewall import set_current_user

    set_current_user("test-user")
    yield
    decorator._policy_engine = None
