from __future__ import annotations

import secrets
from threading import Lock

def demo_password(username: str) -> str:
    return f"{username}@123"


DEMO_USERS = {name: demo_password(name) for name in ("hariharant", "nazur", "sam")}


class AuthStore:
    """In-memory demo users. Password is <username>@123."""

    def __init__(self, users: dict[str, str] | None = None) -> None:
        self._users = dict(users or DEMO_USERS)
        self._tokens: dict[str, str] = {}
        self._lock = Lock()

    def usernames(self) -> list[str]:
        return sorted(self._users)

    def login(self, username: str, password: str) -> str | None:
        name = (username or "").strip()
        expected = self._users.get(name)
        if expected is None or expected != password:
            return None
        token = secrets.token_urlsafe(24)
        with self._lock:
            self._tokens[token] = name
        return token

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            self._tokens.pop(token, None)

    def user_for(self, token: str | None) -> str | None:
        if not token:
            return None
        with self._lock:
            return self._tokens.get(token)
