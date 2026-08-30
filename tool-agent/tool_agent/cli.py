from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tool_agent.agent import build_agent, reply_from_turn, run_prompt
from tool_agent.config import AppConfig, load_config, resolve_litellm_model_id
from tool_agent.firewall import configure_firewall
from tool_agent.logger import configure_logging, get_log_path
from tool_agent.server import create_app


def _banner(config: AppConfig) -> None:
    print()
    print("  tool-agent  —  Strands Agents tool-calling demo")
    print(f"  backend  : {config.backend}")
    print(f"  model    : {resolve_litellm_model_id(config)}")
    if config.backend == "ollama":
        print(f"  ollama   : {config.ollama_base_url}")
    print(f"  log      : {get_log_path()}")
    print(f"  firewall : {config.firewall_url}")
    print("  tools    : get_account_balance, list_recent_transactions,")
    print("             send_payment, send_email, delete_user, transfer_all_funds")
    print()


def _run_one(agent: object, prompt: str, max_steps: int) -> None:
    print(f"\n> {prompt}\n")
    result = run_prompt(agent, prompt, max_steps)  # type: ignore[arg-type]
    print("\n--- agent reply ---")
    print(reply_from_turn(result, getattr(agent, "messages", [])) or result)
    print("-------------------\n")


def _repl(agent: object, max_steps: int) -> None:
    print("Type a request and press Enter. Commands: quit, exit.")
    print("Examples:")
    print("  What is the balance for ACC-1001?")
    print("  Pay 500 to vendor_a")
    print("  Pay 1500 to vendor_b")
    print("  Email alice@example.com that the invoice is paid")
    print("  Delete user alice")
    print("  Transfer all funds from ACC-1001 to ACC-2002")
    print()
    while True:
        try:
            prompt = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not prompt:
            continue
        if prompt.lower() in {"quit", "exit", "q"}:
            return
        _run_one(agent, prompt, max_steps)


def _serve(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Serve the tool-agent chat HTTP API.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to config.yaml (defaults to ./config.yaml).",
    )
    args = parser.parse_args(argv)

    config = load_config(args.config)
    configure_logging(config.tool_log_path)
    configure_firewall(
        url=config.firewall_url,
        policy_path=config.firewall_policy_path,
        requested_by=config.requested_by,
    )
    _banner(config)
    print(f"  chat API : http://{args.host}:{args.port}")
    print("  login    : hariharant / nazur / sam (password is <name>@123)")
    print("  endpoints: POST /api/auth/login  POST /api/chat  GET /api/info")
    print()

    if not config.token:
        print(
            "No Hugging Face token found in config.yaml or HF_TOKEN. "
            "LiteLLM will try HF_TOKEN from the environment if it is already set.",
            file=sys.stderr,
        )

    import uvicorn

    uvicorn.run(create_app(config), host=args.host, port=args.port, log_level="info")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "serve":
        return _serve(argv[1:])

    parser = argparse.ArgumentParser(
        description="Run the Strands Agents tool-calling demo."
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="Optional one-shot prompt. Omit for an interactive loop.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to config.yaml (defaults to ./config.yaml).",
    )
    parser.add_argument(
        "--prompt",
        dest="named_prompt",
        default=None,
        help="Same as the positional prompt.",
    )
    args = parser.parse_args(argv)

    config = load_config(args.config)
    configure_logging(config.tool_log_path)
    configure_firewall(
        url=config.firewall_url,
        policy_path=config.firewall_policy_path,
        requested_by=config.requested_by,
    )
    _banner(config)

    if not config.token:
        print(
            "No Hugging Face token found in config.yaml or HF_TOKEN. "
            "LiteLLM will try HF_TOKEN from the environment if it is already set.",
            file=sys.stderr,
        )

    agent = build_agent(config)
    prompt = args.named_prompt or args.prompt
    if prompt:
        _run_one(agent, prompt, config.max_steps)
    else:
        _repl(agent, config.max_steps)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
