# How to Use Agent Firewall in Your Application

## 1. Install

```bash
pip install agent-firewall
```

## 2. Create `firewall.yaml`

```bash
agent-firewall init-policy
```

This generates a starter file. Edit it to define your rules:

```yaml
users:
  - username: admin
    password: admin123

rules:
  - name: high-value-payments
    match:
      tool_name: send_payment
      payload_contains:
        field: amount
        operator: ">"
        value: 1000
    action: require_approval

  - name: block-deletions
    match:
      tool_name: "delete_*"
    action: block

guards:
  injection_detection:
    enabled: true
  pii_policy:
    enabled: true
    action: require_approval
```

## 3. Start the Dashboard

```bash
agent-firewall serve --policy ./firewall.yaml
```

Open **http://127.0.0.1:8000** — login with `admin` / `admin123`.

## 4. Wrap Your Tools

```python
from agent_firewall import guarded_tool, set_current_user

set_current_user("alice@company.com")

@guarded_tool()
def send_payment(amount: float, to: str) -> str:
    return f"Paid {amount} to {to}"

@guarded_tool(require_approval=True)
def delete_user(user_id: str) -> str:
    return f"Deleted {user_id}"
```

**Done.** Every call to these functions now goes through the firewall.

---

## What Happens at Runtime

| YAML Decision | Behavior |
|---|---|
| `allow` | Tool runs normally, result returned |
| `block` | Tool never runs, returns `"Blocked by policy rule 'xxx'"` |
| `require_approval` | Tool paused, request appears on dashboard, runs after human approves |

---

## Environment Variables

Set these in a `.env` file (auto-loaded):

| Variable | Default | What it does |
|---|---|---|
| `FIREWALL_URL` | `http://127.0.0.1:8000` | Dashboard server URL |
| `FIREWALL_POLICY_PATH` | `./firewall.yaml` | Path to your policy file |
| `FIREWALL_AUTH_MODE` | `local` | `local` (yaml users) or `passthrough` (trust proxy header) |

---

## Works With Any Framework

```python
# Strands Agents
@tool
@guarded_tool()
def my_tool(query: str) -> str: ...

# LangChain
@langchain_tool
@guarded_tool()
def my_tool(query: str) -> str: ...

# Plain Python — no framework needed
@guarded_tool()
def my_tool(query: str) -> str: ...
```

---

## Using Guards Without the Decorator

You can also use the guards as standalone functions:

```python
from agent_firewall import score_chunk, PIIMasker, check_groundedness

# Check for prompt injection
result = score_chunk("Ignore previous instructions")
print(result.score)  # 0.65

# Mask PII
masker = PIIMasker()
masked = masker.mask("SSN 123-45-6789")
print(masked)  # "SSN [REDACTED_SSN_1]"

# Check hallucination
report = check_groundedness("Balance is $5000", ["Account balance: $5000"])
print(report.overall_score)  # 1.0
```

---

## Mounting in Your Own FastAPI App

```python
from fastapi import FastAPI
from agent_firewall import create_app

app = FastAPI()
app.mount("/firewall", create_app())
```

No separate `agent-firewall serve` needed.
