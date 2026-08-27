from __future__ import annotations

import argparse
import os

import uvicorn

from agent_chat.app import create_app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Open a chat window for tool-agent.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument(
        "--agent-url",
        default=os.environ.get("TOOL_AGENT_URL", "http://127.0.0.1:8765"),
        help="tool-agent server URL (or set TOOL_AGENT_URL).",
    )
    args = parser.parse_args(argv)

    print()
    print("  agent-chat")
    print(f"  window : http://{args.host}:{args.port}")
    print(f"  server : {args.agent_url.rstrip('/')}")
    print()

    uvicorn.run(
        create_app(args.agent_url),
        host=args.host,
        port=args.port,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
