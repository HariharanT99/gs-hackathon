from __future__ import annotations

from contextvars import ContextVar

current_user: ContextVar[str] = ContextVar("current_user", default="unknown")


def set_current_user(user_id: str) -> None:
    """Set the requesting user identity for subsequent guarded tool calls."""
    current_user.set(user_id)


def get_current_user() -> str:
    return current_user.get()
