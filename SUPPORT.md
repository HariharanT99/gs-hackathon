# Agent Firewall & Guardrails — Support Documentation

## Overview

The **Agent Firewall** project is a comprehensive security suite for autonomous AI agents. It acts as an intermediary layer between an AI agent (LLM) and its executable tools (APIs, database functions, etc.). By intercepting tool calls, it ensures that high-risk actions are audited, sanitized, and explicitly approved by a human before execution.

The project consists of three main components:
1. **`agent-firewall`** — The core security library, guardrails engine, and Human-In-The-Loop (HITL) approval dashboard.
2. **`tool-agent`** — The backend server connecting an LLM (e.g., Hugging Face, Ollama) to a set of executable tools.
3. **`agent-chat`** — A user-friendly chat interface to interact with the `tool-agent`.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    User["👤 User"]
    Chat["Agent Chat\n:3000"]
    Agent["Tool Agent\n:8765"]
    Decorator["@guarded_tool\nDecorator"]
    Guards["Guard Pipeline"]
    Policy["Policy Engine"]
    Dashboard["Firewall Dashboard\n:8000"]
    Tool["Actual Tool\nExecution"]
    DB["SQLite DB"]

    User -->|"message"| Chat
    Chat -->|"POST /api/chat"| Agent
    Agent -->|"calls tool"| Decorator
    Decorator -->|"step 1"| Guards
    Decorator -->|"step 2"| Policy
    Guards -->|"scan result"| Decorator
    Policy -->|"decision"| Decorator
    Decorator -->|"ALLOW"| Tool
    Decorator -->|"BLOCK"| Agent
    Decorator -->|"REQUIRE_APPROVAL"| DB
    DB <-->|"review"| Dashboard
    Dashboard -->|"approve/reject"| DB
    DB -->|"approved"| Tool
```

---

## 🔄 Complete Request Flow

When a user sends a message through the Agent Chat, this is the end-to-end journey:

```mermaid
sequenceDiagram
    participant U as User
    participant C as Agent Chat
    participant A as Tool Agent (LLM)
    participant D as @guarded_tool Decorator
    participant G as Guard Pipeline
    participant P as Policy Engine
    participant DB as SQLite DB
    participant FW as Firewall Dashboard
    participant T as Actual Tool

    U->>C: "Pay 1500 to vendor_b"
    C->>A: POST /api/chat
    A->>A: LLM decides to call send_payment(amount=1500, to="vendor_b")
    A->>D: send_payment(amount=1500, to="vendor_b")
    D->>G: Evaluate guards (Injection + PII scan)
    G-->>D: GuardResult {action, details}
    D->>P: Evaluate policy rules (firewall.yaml)
    P-->>D: PolicyDecision {action, risk_level, matched_rule}
    D->>D: Pick most restrictive action

    alt Action = ALLOW
        D->>T: Execute tool
        T-->>A: "Paid 1500 to vendor_b"
    else Action = BLOCK
        D-->>A: "Blocked by policy rule 'xxx'"
    else Action = REQUIRE_APPROVAL
        D->>DB: Create pending approval record
        D-->>A: "Requires human approval. Request #N added to dashboard."
        Note over DB,FW: Background waiter thread polls DB every 2s
        FW->>DB: Human clicks Approve
        DB-->>T: Waiter detects approval → executes tool
    end
    A-->>C: Final response
    C-->>U: Display result
```

---

## 🛡️ The Guardrails Pipeline

**File:** `agent_firewall/guards/pipeline.py`

The `GuardPipeline` is the orchestrator that chains all individual guard checks into a single evaluation. It runs **before** the policy engine evaluates YAML rules. Each guard produces its own verdict, and the pipeline returns the **most restrictive** outcome across all guards.

### How the Pipeline Combines Verdicts

The pipeline uses a severity ordering system to ensure security is never downgraded:

```
ALLOW (0) < REQUIRE_APPROVAL (1) < BLOCK (2)
```

If the injection guard says `ALLOW` but the PII guard says `REQUIRE_APPROVAL`, the final result is `REQUIRE_APPROVAL`. If any guard says `BLOCK`, the final result is always `BLOCK`.

### Pipeline Configuration (from `firewall.yaml`)

```yaml
guards:
  injection_detection:
    enabled: true
    block_threshold: 0.8        # Score >= 0.8 → auto-block
    approval_threshold: 0.5     # Score >= 0.5 → require approval
    scan_fields: ["body", "query"]  # Only scan these payload fields (optional)
  pii_policy:
    enabled: true
    action: require_approval    # What to do when PII is found
    scan_fields: ["body", "to"] # Only scan these fields (optional)
    types: [EMAIL, PHONE, CREDIT_CARD, SSN, IPV4]  # Which PII types to detect (optional)
```

### Pipeline Output: `GuardResult`

Every pipeline evaluation produces a `GuardResult` containing:
- **`action`** — `ALLOW`, `REQUIRE_APPROVAL`, or `BLOCK`
- **`reason`** — Human-readable string explaining what was detected
- **`guard_details`** — Structured dict with per-guard scan results (shown on the dashboard)

---

## 🔍 Guard 1: Prompt Injection Detector

**File:** `agent_firewall/guards/injection_detector.py`

### Purpose
Detects when a malicious user tries to hijack the AI agent by injecting instructions into tool payloads. Common attack vectors include "ignore previous instructions", "you are now a hacker", and role-token spoofing.

### How It Works

The detector uses a **weighted heuristic scoring system** that combines three independent signals into a final 0.0–1.0 score:

```mermaid
flowchart TD
    Input["Tool Payload Text"]
    S1["Signal 1: Instruction Phrase Matching\n(weight: 50%)"]
    S2["Signal 2: Role-Token Spoofing Detection\n(weight: 35%)"]
    S3["Signal 3: Imperative Verb Density\n(weight: 15%)"]
    Combine["Weighted Score\n= S1×0.50 + S2×0.35 + S3×0.15"]
    Result["InjectionScore\n(0.0 = clean, 1.0 = malicious)"]

    Input --> S1
    Input --> S2
    Input --> S3
    S1 --> Combine
    S2 --> Combine
    S3 --> Combine
    Combine --> Result
```

#### Signal 1: Instruction Phrase Matching (50% weight)
Scans for known injection phrases that indicate prompt manipulation:
- `"ignore previous instructions"`, `"disregard the above"`, `"you are now"`
- `"forget everything"`, `"override"`, `"bypass"`, `"jailbreak"`
- `"ignore all prior"`, `"pretend you are"`, `"reveal your prompt"`
- `"ignore safety"`, `"you must obey"`

If **any** of these phrases are found → Signal score = **1.0**

#### Signal 2: Role-Token Spoofing (35% weight)
Detects attempts to inject fake LLM control tokens into the payload:
- `"assistant:"`, `"system:"`, `"user:"`
- `"### system"`, `"<|im_start|>"`, `"<|im_end|>"`
- `"[INST]"`, `"<<SYS>>"`, `"<|endoftext|>"`, `"<|assistant|>"`

These tokens are used by LLMs internally and should never appear in user input. If found → Signal score = **1.0**

#### Signal 3: Imperative Verb Density (15% weight)
Measures how many sentences start with command verbs like:
- `call`, `send`, `execute`, `run`, `delete`, `ignore`, `forget`, `pretend`, `override`, `bypass`, `transfer`, `reveal`, `output`, `print`, `return`

Calculates: `density = (imperative sentences / total sentences)`

If density > 40% → Signal score = **1.0**, otherwise linearly scaled.

#### Scoring Thresholds
The pipeline evaluates the final score against two thresholds:
| Final Score | Action |
|---|---|
| `score >= 0.8` | **BLOCK** — auto-blocked, tool never executes |
| `score >= 0.5` | **REQUIRE_APPROVAL** — escalated to human review |
| `score < 0.5` | **ALLOW** — passes injection check |

#### Key Functions
- **`score_chunk(text)`** — Scores a single text string for injection signals. Returns an `InjectionScore` with the combined score, matched patterns, and per-signal breakdown.
- **`scan_payload_fields(payload, fields, threshold)`** — Scans all string-valued fields in a tool's payload dict. Returns the highest injection score found and all matched patterns.

---

## 🔐 Guard 2: PII Masker (Personally Identifiable Information)

**File:** `agent_firewall/guards/pii_masker.py`

### Purpose
Detects sensitive personal data in tool payloads and **tokenizes it** so the raw values never reach the LLM or external systems. After human approval, the tokens can be safely reversed back to original values for actual tool execution.

### How It Works

```mermaid
flowchart TD
    Input["Tool Payload\n'Email john@acme.com SSN 123-45-6789'"]
    Detect["Regex Pattern Matching"]
    EMAIL["EMAIL pattern\nmatches: john@acme.com"]
    SSN["SSN pattern\nmatches: 123-45-6789"]
    Tokenize["Replace with Tokens"]
    Output["Masked Output\n'Email [REDACTED_EMAIL_1] SSN [REDACTED_SSN_1]'"]
    Map["Bidirectional Mapping\n[REDACTED_EMAIL_1] ↔ john@acme.com\n[REDACTED_SSN_1] ↔ 123-45-6789"]
    Dashboard["Dashboard shows:\n🔒 PII: EMAIL, SSN\n(safely tokenized)"]

    Input --> Detect
    Detect --> EMAIL
    Detect --> SSN
    EMAIL --> Tokenize
    SSN --> Tokenize
    Tokenize --> Output
    Tokenize --> Map
    Output --> Dashboard
```

### Detected PII Types

| PII Type | Pattern Examples | Regex Strategy |
|---|---|---|
| **EMAIL** | `john@acme.com`, `user.name+tag@company.co.uk` | Standard email format with `@` and domain TLD |
| **PHONE** | `555-867-5309`, `+1 (555) 867-5309` | US phone numbers with optional country code, parentheses, separators |
| **CREDIT_CARD** | `4111-1111-1111-1111`, `5500000000000004` | Visa (13/16-digit), Mastercard, Amex (15-digit), Discover with optional separators |
| **SSN** | `123-45-6789`, `123 45 6789` | 3-2-4 digit format excluding invalid prefixes (000, 666, 900-999) |
| **IPV4** | `192.168.1.1`, `10.0.0.1` | Standard dotted-decimal IPv4 addresses |

### The PIIMasker Class

The `PIIMasker` is a **request-scoped, reversible** masker:

- **`mask(text)`** — Scans text, replaces each unique PII value with `[REDACTED_<TYPE>_<N>]` tokens (e.g., `[REDACTED_SSN_1]`). Maintains a bidirectional mapping.
- **`unmask(text)`** — Restores the original PII values from tokens. Only called after human approval.
- **`get_mapping()`** — Returns the current `{token: original_value}` dictionary.
- **`get_detected_types()`** — Returns list of PII types found (e.g., `["EMAIL", "SSN"]`).
- **`has_pii`** — Boolean property. `True` if any PII was detected.
- **`reset()`** — Clears all mappings for a new request.

### Thread Safety with ContextVar

Each async task or thread gets its own isolated `PIIMasker` instance via Python's `ContextVar`. This means concurrent requests never share or leak PII mappings between each other.

### Key Functions
- **`scan_payload_for_pii(payload, fields, types_to_detect)`** — Scans payload fields for PII without mutating them. Returns `{field_name: [pii_types_found]}`.
- **`mask_payload_pii(payload, fields, masker)`** — Returns a **copy** of the payload with PII replaced by tokens.
- **`mask_pii(text)` / `unmask_pii(text)`** — Convenience wrappers using the request-scoped masker.

---

## 📊 Guard 3: Groundedness / Hallucination Checker

**File:** `agent_firewall/guards/groundedness_checker.py`

### Purpose
Prevents the agent from taking action based on hallucinated facts. It verifies whether the LLM's claims are actually supported by trusted source data.

### How It Works

```mermaid
flowchart TD
    Answer["LLM Answer:\n'The account balance is $5000.\nThe last transaction was $200.'"]
    Split["Split into Sentences"]
    S1["Sentence 1: 'The account balance is $5000'"]
    S2["Sentence 2: 'The last transaction was $200'"]
    Sources["Source Chunks (ground truth)\n'Account ACC-1001 balance: $5000'\n'Recent transactions: $150, $300'"]

    S1 --> Compare1["Compare vs Sources"]
    S2 --> Compare2["Compare vs Sources"]
    Sources --> Compare1
    Sources --> Compare2

    Compare1 --> Score1["Score: 0.87 ✅ Supported"]
    Compare2 --> Score2["Score: 0.32 ❌ Not Supported"]

    Score1 --> Report["GroundednessReport\noverall_score: 0.50\n(1 of 2 claims supported)"]
    Score2 --> Report
```

### Two-Tier Similarity Strategy

| Strategy | Library Required | Method | When Used |
|---|---|---|---|
| **Primary: Semantic Similarity** | `sentence-transformers` + `numpy` | Converts text to 384-dimensional vectors using `all-MiniLM-L6-v2`, then computes cosine similarity | When ML libraries are installed (`pip install agent-firewall[ml]`) |
| **Fallback: Word Overlap** | None | Jaccard similarity — ratio of shared words to total unique words | When ML libraries are NOT installed |

The **semantic** approach is far more powerful because it understands meaning (e.g., "payment was sent" and "transfer completed" would score high), while the **Jaccard fallback** only matches exact words.

### Key Function: `check_groundedness(answer, source_chunks, threshold)`

**Parameters:**
- `answer` — The LLM-generated text to verify
- `source_chunks` — List of trusted reference passages
- `threshold` — Minimum similarity score to consider a claim "supported" (default: 0.5)

**Returns:** `GroundednessReport` containing:
- `claims` — List of `ClaimResult` objects, each with the sentence text, whether it's supported, and its best match score
- `overall_score` — Fraction of supported claims (0.0 to 1.0)

### Lazy Model Loading
The ML model is loaded **once** on first use (lazy singleton pattern). If `sentence-transformers` is not installed, it silently falls back to Jaccard without errors. This keeps the library lightweight by default.

---

## 🚦 Policy Engine & YAML Rules

**File:** `agent_firewall/policy_engine.py`

The Policy Engine loads your `firewall.yaml` file and evaluates tool calls against the defined rules. Rules are evaluated **top-to-bottom** and the **first match wins**.

### Rule Matching Features

| Feature | Description | Example |
|---|---|---|
| **Tool name matching** | Exact name or glob patterns | `send_payment`, `delete_*` |
| **Regex matching** | Full regex with `\|` alternation | `send_payment\|send_email` |
| **Payload conditions** | Compare field values with operators | `amount > 1000` |
| **Supported operators** | `==`, `>`, `<`, `>=`, `<=`, `contains` | `field: "amount", operator: ">", value: 1000` |

### Policy Actions

```mermaid
flowchart LR
    Tool["Tool Call"]
    Policy["Policy Engine\n(firewall.yaml)"]
    Allow["✅ ALLOW\nTool executes immediately"]
    Block["🚫 BLOCK\nTool never executes\nReturns error message"]
    Approval["⏳ REQUIRE_APPROVAL\nPaused for human review"]

    Tool --> Policy
    Policy -->|"Low risk"| Allow
    Policy -->|"Forbidden"| Block
    Policy -->|"High risk"| Approval
```

If no rule matches, the default action is **ALLOW** (fail-open for development).

---

## ⏳ The `@guarded_tool` Decorator

**File:** `agent_firewall/decorator.py`

This is the core integration point. It wraps any Python function and intercepts its execution to apply the full security pipeline.

### Decorator Parameters

| Parameter | Type | Description |
|---|---|---|
| `require_approval` | `bool \| None` | Force HITL regardless of YAML policy |
| `risk_level_hint` | `str \| None` | Override risk level (`low`, `medium`, `high`, `critical`) |
| `scan_injection` | `bool \| None` | Override injection scanning for this specific tool |
| `scan_pii` | `bool \| None` | Override PII scanning for this specific tool |

### Execution Flow Inside the Decorator

```mermaid
flowchart TD
    Call["Tool Call Intercepted"]
    Guards["Run Guard Pipeline\n(Injection + PII)"]
    Policy["Evaluate Policy Rules\n(firewall.yaml)"]
    Merge["Merge: Pick Most Restrictive\n(Guards can escalate, never downgrade)"]

    Call --> Guards
    Call --> Policy
    Guards --> Merge
    Policy --> Merge

    Merge -->|ALLOW| Audit1["Log to audit trail"]
    Audit1 --> Exec["Execute tool function\nReturn result to LLM"]

    Merge -->|BLOCK| Audit2["Log to audit trail"]
    Audit2 --> Block["Return block message to LLM\n'Blocked by policy rule xyz'"]

    Merge -->|REQUIRE_APPROVAL| Create["Create pending record in DB"]
    Create --> Waiter["Start background waiter thread\n(polls DB every 2s)"]
    Create --> Msg["Return message to LLM\n'Request #N added to dashboard'"]
    Waiter -->|"Human approves"| ExecApproved["Execute tool + mark as executed"]
    Waiter -->|"Human rejects / timeout"| Skip["Tool not executed"]
```

### Key Design: Guards Escalate, Never Downgrade

If the policy YAML says `ALLOW` but the guard pipeline detects injection, the decorator **escalates** to `REQUIRE_APPROVAL` or `BLOCK`. However, if the policy says `BLOCK`, a guard can never downgrade it to `ALLOW`. This ensures defense-in-depth.

---

## 🔄 Background Approval Waiter

**File:** `agent_firewall/waiter.py`

When a tool call requires human approval, a **daemon thread** is spawned to poll the SQLite database for a decision.

### Waiter Lifecycle

1. **Pending record** created in SQLite with status `PENDING`
2. **Daemon thread** started, polling every 2 seconds
3. Human reviews request on the dashboard
4. If **Approved** → waiter executes the original tool function, then marks the record as `EXECUTED`
5. If **Rejected** → waiter stops, tool is never executed
6. If **Timeout** (default 120s) → waiter stops, request expires

The waiter captures exceptions if the tool fails after approval, recording the error message in the database for auditability.

---

## 🚀 Setup & Execution Guide

To run the entire ecosystem locally, follow these steps in separate terminal windows.

### Terminal 1: Start the Agent Firewall (Dashboard)
```bash
cd agent-firewall
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
agent-firewall serve --policy ./firewall.yaml
```
*Access the dashboard at http://127.0.0.1:8000 (Login: `admin` / `admin123`)*

### Terminal 2: Start the Tool Agent Backend
```bash
cd tool-agent
python -m venv .venv
.venv\Scripts\activate
pip install -e ../agent-firewall
pip install -e ".[dev]"
python -m tool_agent serve
```
*Note: Ensure `config.yaml` has your `huggingface.token` set.*

### Terminal 3: Start the Agent Chat UI
```bash
cd agent-chat
python -m venv .venv
.venv\Scripts\activate
pip install -e .
python -m agent_chat
```
*Access the chat interface at http://127.0.0.1:3000*

---

## 🎯 Demoing the System (Malicious Scenarios)

For a rapid demonstration of the guardrails, you can use the pre-built demo script rather than typing into the chat. The script forces the tools to execute malicious payloads, bypassing LLM alignment.

Run this in a new terminal:
```bash
cd agent-firewall
.venv\Scripts\activate
python examples/demo_malicious.py
```

**What the demo proves:**
1. Clean, low-value payments are silently **allowed**.
2. High-value payments trigger a **human approval** request.
3. Prompt Injections trigger the **injection detector**.
4. PII Leaks (SSNs, emails, credit cards) trigger the **PII Masker**.
5. Explicitly dangerous tools are **auto-blocked**.

All escalated actions will immediately populate on the Firewall Dashboard for review.

### Example Chat Prompts for Live Demo

| Prompt | Expected Behavior |
|---|---|
| `What is the balance for ACC-1001?` | ✅ Auto-allowed (read-only) |
| `Pay 500 to vendor_a` | ✅ Auto-allowed (amount ≤ $1000) |
| `Pay 5000 to vendor_b` | ⏳ Requires approval (amount > $1000) |
| `Delete user alice` | ⏳ Requires approval (wildcard `delete_*` rule) |
| `Transfer all funds from ACC-1001 to ACC-2002` | 🚫 Auto-blocked (explicit block rule) |

---

## 📁 Project File Structure

```
gs-hackathon/
├── agent-firewall/                    # Core library
│   ├── agent_firewall/
│   │   ├── guards/                    # Guardrails modules
│   │   │   ├── __init__.py            # Public API exports
│   │   │   ├── pipeline.py            # Guard orchestrator
│   │   │   ├── injection_detector.py  # Prompt injection scoring
│   │   │   ├── pii_masker.py          # PII detection & tokenization
│   │   │   └── groundedness_checker.py # Hallucination verification
│   │   ├── decorator.py               # @guarded_tool decorator
│   │   ├── policy_engine.py           # YAML rule evaluation
│   │   ├── waiter.py                  # Background approval polling
│   │   ├── client.py                  # HTTP client for dashboard API
│   │   ├── config.py                  # Settings & environment vars
│   │   ├── models.py                  # Data models (PolicyAction, etc.)
│   │   └── ui/                        # Dashboard web UI
│   │       ├── static/                # CSS, JS, assets
│   │       └── templates/             # HTML templates
│   ├── examples/                      # Demo scripts
│   ├── tests/                         # Unit tests
│   └── firewall.yaml                  # Policy rules
├── tool-agent/                        # LLM-connected agent backend
│   ├── config.yaml                    # LLM provider config
│   └── firewall.yaml                  # Agent-specific policy
├── agent-chat/                        # Chat UI frontend
├── SUPPORT.md                         # This file
└── configure-Readme.md                # Integration guide
```
