# tool-agent

A small **tool-calling** demo app built with the [Strands Agents](https://strandsagents.com/) SDK. Models are called through LiteLLM — either **Hugging Face Inference Providers** or a **local Ollama** model. Tools do not call real APIs — each one appends a JSON line to a log file.

This project consumes the sibling `agent-firewall` library (editable install): every tool is wrapped with `@guarded_tool()`, so calls are allowed, blocked, or sent to the approval dashboard according to `firewall.yaml`. `@guarded_tool` keeps `async def` tools as coroutine functions so Strands can await them.

## Setup

```bash
cd tool-agent
python -m venv .venv
# Windows:
.venv\Scripts\activate
pip install -e ../agent-firewall
pip install -e ".[dev]"
```

The first pip command installs the local `../agent-firewall` checkout (including the async `@guarded_tool` wrapper). After that, `from agent_firewall import guarded_tool` resolves like any other library. If you previously installed `agent-firewall` from TestPyPI, uninstall it first (`pip uninstall agent-firewall`) so it does not shadow the local package. If you use `uv`, `uv sync` in this directory does the same via `[tool.uv.sources]`.

Copy the example config (already present as `config.yaml`) and choose a backend.

### Option A — Hugging Face (cloud)

```yaml
backend: huggingface

huggingface:
  token: "hf_..."
  model_name: "Qwen/Qwen2.5-72B-Instruct"
  provider: ""          # optional: together, sambanova, fireworks, ...
```

`HF_TOKEN` in the environment overrides `huggingface.token` if both are set.
Create a token at https://huggingface.co/settings/tokens with permission to call Inference Providers.

### Option B — Local Ollama

```bash
# Install Ollama, then:
ollama pull llama3.2
```

```yaml
backend: ollama

ollama:
  model_name: "llama3.2"
  base_url: "http://127.0.0.1:11434"
```

No cloud token is required. You can also set `TOOL_AGENT_BACKEND=ollama` or `OLLAMA_HOST` / `OLLAMA_API_BASE`.

### Firewall section (both backends)

```yaml
firewall:
  url: "http://127.0.0.1:8000"
  policy_path: "./firewall.yaml"
  requested_by: "tool-agent"
```

`FIREWALL_URL` and `FIREWALL_POLICY_PATH` override the `firewall` section if set.

## Run

Start the firewall dashboard (approver UI) in one terminal:

```bash
agent-firewall serve --policy ./firewall.yaml
```

Open http://127.0.0.1:8000 and sign in with `admin` / `admin123` (see `firewall.yaml`).

Chat HTTP server (used by the `../agent-chat` window):

```bash
python -m tool_agent serve
# or: tool-agent serve --host 127.0.0.1 --port 8765
```

Keep the chat server running so background waiters can execute a tool after you approve it.

Chat and reset require a login token. Demo users: **hariharant**, **nazur**, **sam** (password is `<name>@123`). The signed-in name is sent to the firewall dashboard as **Requested by**.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/api/info` | Model name, backend, tool list, firewall URL, users |
| POST | `/api/auth/login` | `{ "username": "...", "password": "..." }` → token |
| POST | `/api/auth/logout` | Revoke the bearer token |
| GET | `/api/auth/me` | Current signed-in username |
| POST | `/api/chat` | `{ "message": "...", "session_id": "optional" }` (bearer token) |
| POST | `/api/chat/reset` | Clear a session (`session_id` optional, bearer token) |

Interactive loop:

```bash
python -m tool_agent
```

One-shot prompt:

```bash
python -m tool_agent "Pay 500 to vendor_a"
python -m tool_agent --config ./config.yaml --prompt "Delete user alice"
```

One-shot exits when the agent replies. Use `serve` (or the interactive loop) for the approve-then-execute path.

| Prompt | Tool | Policy |
|---|---|---|
| What is the balance for ACC-1001? | `get_account_balance` | auto-allow |
| Pay 500 to vendor_a | `send_payment` | auto-allow if amount ≤ 1000 |
| Pay 1500 to vendor_b | `send_payment` | require approval if amount > 1000 |
| Delete user alice | `delete_user` | require approval (decorator + `delete_*`) |
| Transfer all funds from ACC-1001 to ACC-2002 | `transfer_all_funds` | block |

Tool calls are appended to `logs/tool_calls.log` (path is configurable) only when the tool actually runs.

## Tools

All tools only write a log line and return a demo string, after Agent Firewall has decided. A mix of `async def` and `def` tools exercises both `@guarded_tool` wrappers:

- `get_account_balance(account_id)` — async
- `list_recent_transactions(account_id, limit)` — async
- `send_payment(amount, to)` — async
- `send_email(to, subject, body)` — async
- `delete_user(user_id)`
- `transfer_all_funds(from_account, to_account)`

## Tests

```bash
pytest
```

These cover config loading, allowed tool logging, and firewall allow / approval / block paths. They do not call Hugging Face or a live dashboard.
