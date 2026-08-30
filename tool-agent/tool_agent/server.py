from __future__ import annotations

import threading
import uuid
from typing import Any

from fastapi import FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent_firewall import set_current_user
from tool_agent.agent import (
    build_agent,
    reply_from_turn,
    run_prompt,
    tools_used_from_messages,
)
from tool_agent.auth import AuthStore
from tool_agent.config import AppConfig, load_config, resolve_litellm_model_id
from tool_agent.firewall import configure_firewall
from tool_agent.logger import configure_logging, get_log_path
from tool_agent.tools import get_tools


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    tools_used: list[str] = Field(default_factory=list)


class ResetRequest(BaseModel):
    session_id: str | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class LoginResponse(BaseModel):
    username: str
    token: str


class SessionStore:
    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._sessions: dict[str, Any] = {}
        self._lock = threading.Lock()

    def get_or_create(self, session_id: str | None) -> tuple[str, Any]:
        sid = (session_id or "").strip() or str(uuid.uuid4())
        with self._lock:
            agent = self._sessions.get(sid)
            if agent is None:
                agent = build_agent(self._config, quiet=True)
                self._sessions[sid] = agent
            return sid, agent

    def reset(self, session_id: str | None) -> str:
        sid = (session_id or "").strip() or str(uuid.uuid4())
        with self._lock:
            self._sessions[sid] = build_agent(self._config, quiet=True)
        return sid


def _bearer_token(authorization: str | None) -> str | None:
    header = (authorization or "").strip()
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return None


def create_app(config: AppConfig | None = None) -> FastAPI:
    cfg = config or load_config()
    configure_logging(cfg.tool_log_path)
    configure_firewall(
        url=cfg.firewall_url,
        policy_path=cfg.firewall_policy_path,
        requested_by=cfg.requested_by,
    )
    store = SessionStore(cfg)
    auth = AuthStore()

    app = FastAPI(title="tool-agent", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.config = cfg
    app.state.sessions = store
    app.state.auth = auth

    def require_user(authorization: str | None) -> str:
        username = auth.user_for(_bearer_token(authorization))
        if username is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
        return username

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/info")
    def info() -> dict[str, Any]:
        return {
            "model": resolve_litellm_model_id(cfg),
            "backend": cfg.backend,
            "tools": [t.tool_name for t in get_tools()],
            "log": str(get_log_path()),
            "max_steps": cfg.max_steps,
            "firewall_url": cfg.firewall_url,
            "users": auth.usernames(),
        }

    @app.get("/api/auth/users")
    def auth_users() -> dict[str, list[str]]:
        return {"users": auth.usernames()}

    @app.post("/api/auth/login", response_model=LoginResponse)
    def login(body: LoginRequest) -> LoginResponse:
        token = auth.login(body.username, body.password)
        if token is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
        return LoginResponse(username=body.username.strip(), token=token)

    @app.post("/api/auth/logout")
    def logout(authorization: str | None = Header(default=None)) -> dict[str, bool]:
        auth.logout(_bearer_token(authorization))
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(authorization: str | None = Header(default=None)) -> dict[str, str]:
        return {"username": require_user(authorization)}

    @app.post("/api/chat", response_model=ChatResponse)
    def chat(body: ChatRequest, authorization: str | None = Header(default=None)) -> ChatResponse:
        username = require_user(authorization)
        session_id, agent = store.get_or_create(body.session_id)
        set_current_user(username)
        try:
            result = run_prompt(agent, body.message.strip(), cfg.max_steps)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc) or exc.__class__.__name__) from exc
        messages = getattr(agent, "messages", [])
        return ChatResponse(
            session_id=session_id,
            reply=reply_from_turn(result, messages) or "(empty reply)",
            tools_used=tools_used_from_messages(messages),
        )

    @app.post("/api/chat/reset")
    def reset(
        body: ResetRequest | None = None,
        authorization: str | None = Header(default=None),
    ) -> dict[str, str]:
        require_user(authorization)
        session_id = store.reset(body.session_id if body else None)
        return {"session_id": session_id}

    return app
