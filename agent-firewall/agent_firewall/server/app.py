from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from agent_firewall.config import get_settings, resolve_path
from agent_firewall.db.models import init_db, make_session_factory
from agent_firewall.policy_engine import PolicyEngine
from agent_firewall.server.api import api_router
from agent_firewall.server.auth import auth_router, get_session_user, seed_users_from_policy
from agent_firewall.server.expiry import expiry_loop

UI_DIR = Path(__file__).resolve().parent.parent / "ui"
TEMPLATES_DIR = UI_DIR / "templates"
STATIC_DIR = UI_DIR / "static"


def create_app(
    db_path: str | None = None,
    policy_path: str | None = None,
    auth_mode: str | None = None,
) -> FastAPI:
    settings = get_settings(db_path=db_path, policy_path=policy_path)
    db_file = str(resolve_path(settings.db_path))
    policy_file = str(resolve_path(settings.policy_path))
    mode = (auth_mode or settings.auth_mode).lower()

    engine, session_factory = make_session_factory(db_file)
    init_db(engine)

    policy = PolicyEngine(policy_file) if Path(policy_file).exists() else PolicyEngine(rules=[])

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Seed users from policy file if present.
        db = session_factory()
        try:
            if Path(policy_file).exists():
                policy.reload()
                seed_users_from_policy(db, policy.users)
        finally:
            db.close()
        task = asyncio.create_task(expiry_loop(session_factory))
        yield
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    app = FastAPI(title="Agent Firewall", version="0.1.0", lifespan=lifespan)
    app.state.session_factory = session_factory
    app.state.auth_mode = mode
    app.state.passthrough_header = settings.passthrough_header
    app.state.policy_path = policy_file
    app.state.db_path = db_file

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret,
        session_cookie="agent_firewall_session",
        same_site="lax",
        https_only=False,
    )

    app.include_router(api_router)
    app.include_router(auth_router)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    def _user_ctx(request: Request):
        db = session_factory()
        try:
            user = get_session_user(request, db)
            return user
        finally:
            db.close()

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request):
        user = _user_ctx(request)
        if user is not None and getattr(user, "id", 0):
            return RedirectResponse("/", status_code=302)
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": None, "auth_mode": mode},
        )

    @app.post("/login", response_class=HTMLResponse)
    def login_submit(
        request: Request,
        username: str = Form(...),
        password: str = Form(...),
    ):
        from agent_firewall.server.auth import verify_password
        from agent_firewall.db.models import User

        if mode != "local":
            return templates.TemplateResponse(
                request,
                "login.html",
                {"error": "Local login disabled (passthrough mode).", "auth_mode": mode},
                status_code=400,
            )
        db = session_factory()
        try:
            user = db.query(User).filter(User.username == username).first()
            if user is None or not verify_password(password, user.password_hash):
                return templates.TemplateResponse(
                    request,
                    "login.html",
                    {"error": "Invalid username or password.", "auth_mode": mode},
                    status_code=401,
                )
            request.session["user_id"] = user.id
        finally:
            db.close()
        return RedirectResponse("/", status_code=302)

    @app.post("/logout")
    def logout_form(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=302)

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request):
        user = _user_ctx(request)
        if user is None:
            return RedirectResponse("/login", status_code=302)
        return templates.TemplateResponse(
            request,
            "dashboard.html",
            {
                "user": user,
                "auth_mode": mode,
            },
        )

    @app.get("/health")
    def health():
        return {"ok": True, "auth_mode": mode, "db_path": db_file}

    return app
