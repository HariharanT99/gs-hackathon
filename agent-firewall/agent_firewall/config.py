from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    firewall_url: str = "http://127.0.0.1:8000"
    db_path: str = "./firewall.db"
    policy_path: str = "./firewall.yaml"
    auth_mode: str = "local"  # local | passthrough
    session_secret: str = "dev-secret-change-me"
    passthrough_header: str = "X-Forwarded-User"
    poll_interval_seconds: float = 1.5


def get_settings(
    db_path: str | None = None,
    policy_path: str | None = None,
    firewall_url: str | None = None,
) -> Settings:
    return Settings(
        firewall_url=(firewall_url or os.getenv("FIREWALL_URL", "http://127.0.0.1:8000")).rstrip(
            "/"
        ),
        db_path=db_path or os.getenv("FIREWALL_DB_PATH", "./firewall.db"),
        policy_path=policy_path or os.getenv("FIREWALL_POLICY_PATH", "./firewall.yaml"),
        auth_mode=os.getenv("FIREWALL_AUTH_MODE", "local").lower(),
        session_secret=os.getenv("FIREWALL_SESSION_SECRET", "dev-secret-change-me"),
        passthrough_header=os.getenv("FIREWALL_PASSTHROUGH_HEADER", "X-Forwarded-User"),
        poll_interval_seconds=float(os.getenv("FIREWALL_POLL_INTERVAL", "1.5")),
    )


def resolve_path(path: str) -> Path:
    return Path(path).expanduser().resolve()
