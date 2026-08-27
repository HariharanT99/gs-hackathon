from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from agent_firewall.db.models import User


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algo, salt, expected = password_hash.split("$", 2)
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(digest.hex(), expected)


class LoginRequest(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str


def get_db(request: Request):
    session_factory = request.app.state.session_factory
    db: Session = session_factory()
    try:
        yield db
    finally:
        db.close()


DbSession = Annotated[Session, Depends(get_db)]


def get_session_user(request: Request, db: DbSession) -> User | None:
    auth_mode = request.app.state.auth_mode
    if auth_mode == "passthrough":
        header = request.app.state.passthrough_header
        identity = request.headers.get(header)
        if not identity:
            return None
        # Synthesize a lightweight user object for decide/audit attribution.
        user = db.query(User).filter(User.username == identity).first()
        if user:
            return user
        # Virtual user (not persisted) for passthrough identities.
        virtual = User(id=0, username=identity, password_hash="", display_name=identity)
        return virtual

    user_id = request.session.get("user_id")
    if not user_id:
        return None
    return db.get(User, user_id)


def require_user(request: Request, db: DbSession) -> User:
    user = get_session_user(request, db)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    return user


CurrentUser = Annotated[User, Depends(require_user)]

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])


@auth_router.post("/login", response_model=UserOut)
def login(body: LoginRequest, request: Request, db: DbSession) -> UserOut:
    if request.app.state.auth_mode != "local":
        raise HTTPException(status_code=400, detail="Local login disabled in passthrough mode")
    user = db.query(User).filter(User.username == body.username).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    request.session["user_id"] = user.id
    return UserOut(id=user.id, username=user.username, display_name=user.display_name)


@auth_router.post("/logout")
def logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}


@auth_router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut(id=user.id, username=user.username, display_name=user.display_name)


def seed_users_from_policy(db: Session, users: list[dict]) -> int:
    created = 0
    for entry in users:
        username = entry.get("username")
        password = entry.get("password")
        display_name = entry.get("display_name") or username
        if not username or not password:
            continue
        existing = db.query(User).filter(User.username == username).first()
        if existing:
            continue
        db.add(
            User(
                username=username,
                password_hash=hash_password(password),
                display_name=display_name,
            )
        )
        created += 1
    if created:
        db.commit()
    return created
