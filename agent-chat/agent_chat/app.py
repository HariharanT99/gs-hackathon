from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

UI_DIR = Path(__file__).resolve().parent / "ui"
TEMPLATES = Jinja2Templates(directory=str(UI_DIR / "templates"))


def create_app(agent_url: str = "http://127.0.0.1:8765") -> FastAPI:
    app = FastAPI(title="agent-chat", version="0.1.0")
    app.state.agent_url = agent_url.rstrip("/")
    app.mount("/static", StaticFiles(directory=str(UI_DIR / "static")), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return TEMPLATES.TemplateResponse(
            request,
            "index.html",
            {"agent_url": app.state.agent_url},
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "agent_url": app.state.agent_url}

    return app
