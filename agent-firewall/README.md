# Agent Firewall

Human-in-the-loop approval for Python agent tool calls.

Install the library, decorate tools, run `agent-firewall serve`, and approve high-risk actions from a self-hosted dashboard with real login.

## Quick start

```bash
cd agent-firewall
python -m venv .venv
# Windows:
.venv\Scripts\activate
pip install -e ".[dev]"
agent-firewall init-policy
agent-firewall serve --policy ./firewall.yaml
```

In another terminal:

```bash
python examples/demo_payment_tool.py
```

Open http://127.0.0.1:8000 and sign in with demo users from `firewall.yaml` (e.g. `admin` / `admin123`).

- `send_payment(amount=500)` → auto-allow
- `send_payment(amount=1500)` → pending approval on the dashboard

## Integrate into any Python project

```python
from agent_firewall import guarded_tool, set_current_user

set_current_user("alice@company.com")

@guarded_tool()
def send_payment(amount: float, to: str) -> str:
    ...

# Force HITL regardless of YAML:
@guarded_tool(require_approval=True)
def delete_account(user_id: str) -> str:
    ...
```

Set `FIREWALL_URL` if the dashboard is not on `http://127.0.0.1:8000`.
Set `FIREWALL_POLICY_PATH` to your YAML policy file.

## Groundedness (post-answer)

After your RAG agent generates an answer, check business claims against retrieved chunks. Greetings, questions, and “I don’t know” lines are skipped. Weakly grounded sentences are marked in the returned text; they are not sent to the approval dashboard.

```python
from agent_firewall import check_groundedness, format_grounded_answer

report = check_groundedness(answer, source_chunks)
user_visible = format_grounded_answer(answer, report)
```

This uses embedding cosine similarity (`all-MiniLM-L6-v2`), not a full entailment model. Threshold `0.5` is a demo default. Install `agent-firewall[ml]` for the embedding backend; without it the checker falls back to word overlap.

## Mount into your own FastAPI app

```python
from fastapi import FastAPI
from agent_firewall import create_app

app = FastAPI()
app.mount("/agent-firewall", create_app())
```

Auth modes:

- `FIREWALL_AUTH_MODE=local` (default): username/password from policy YAML
- `FIREWALL_AUTH_MODE=passthrough`: trust `X-Forwarded-User` (or `FIREWALL_PASSTHROUGH_HEADER`) from your parent app / reverse proxy

## Policy YAML

See `firewall.example.yaml`. Rules are evaluated top-to-bottom; first match wins.
Decorator `require_approval=True` overrides YAML and forces HITL.
If no rule matches, the default is **allow** (fail-open for the hackathon).

## Same machine vs future cross-machine

**Now:** agent and dashboard on the same host; SQLite file owned by the server process; agent talks over HTTP to `FIREWALL_URL`.

**Future:** remote `FIREWALL_URL` over HTTPS, Postgres, SSO/JWT, optional React package consuming the same API.

## Non-goals (v1)

- OAuth/SSO beyond local + passthrough stub
- Full NLI entailment for groundedness (cosine similarity only)
- WebSockets (polling is used)
- Auto-starting the server on first tool call
