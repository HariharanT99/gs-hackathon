from __future__ import annotations

import os
from pathlib import Path

from agent_firewall import set_current_user
from agent_firewall import decorator as firewall_decorator


def configure_firewall(*, url: str, policy_path: Path, requested_by: str) -> None:
    """Point the installed Agent Firewall client at this app's dashboard and policy."""
    os.environ["FIREWALL_URL"] = url.rstrip("/")
    os.environ["FIREWALL_POLICY_PATH"] = str(Path(policy_path).expanduser().resolve())
    firewall_decorator._policy_engine = None
    set_current_user(requested_by)
