from __future__ import annotations

import argparse
from pathlib import Path
import shutil

import uvicorn

from agent_firewall.config import get_settings


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="agent-firewall", description="Agent Firewall CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="Start API + approval dashboard")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--db", default=None, help="SQLite DB path")
    serve.add_argument("--policy", default=None, help="firewall.yaml path")
    serve.add_argument("--reload", action="store_true")

    init = sub.add_parser("init-policy", help="Copy firewall.example.yaml to ./firewall.yaml")
    init.add_argument("--force", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "init-policy":
        src = Path(__file__).resolve().parent.parent / "firewall.example.yaml"
        # example lives at package root next to pyproject when installed editable
        candidates = [
            Path.cwd() / "firewall.example.yaml",
            Path(__file__).resolve().parents[1] / "firewall.example.yaml",
            Path(__file__).resolve().parents[2] / "firewall.example.yaml",
        ]
        example = next((p for p in candidates if p.exists()), None)
        if example is None:
            raise SystemExit("firewall.example.yaml not found")
        dest = Path.cwd() / "firewall.yaml"
        if dest.exists() and not args.force:
            raise SystemExit(f"{dest} already exists (use --force to overwrite)")
        shutil.copy(example, dest)
        print(f"Wrote {dest}")
        return

    if args.command == "serve":
        settings = get_settings(db_path=args.db, policy_path=args.policy)
        if args.db:
            import os

            os.environ["FIREWALL_DB_PATH"] = args.db
        if args.policy:
            import os

            os.environ["FIREWALL_POLICY_PATH"] = args.policy

        policy_path = Path(settings.policy_path)
        if not policy_path.exists():
            print(
                f"Warning: policy file not found at {policy_path.resolve()}. "
                f"Run `agent-firewall init-policy` or pass --policy."
            )

        uvicorn.run(
            "agent_firewall.server.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=args.reload,
        )


if __name__ == "__main__":
    main()
