# agent-chat

A simple browser chat window for the `tool-agent` HTTP server.

## Setup

Start the agent server first (from `tool-agent`):

```bash
cd ../tool-agent
.venv\Scripts\activate
python -m tool_agent serve
```

Then start this window:

```bash
cd ../agent-chat
python -m venv .venv
.venv\Scripts\activate
pip install -e .
python -m agent_chat
```

Open http://127.0.0.1:3000 and sign in before chatting.

Demo users (password is `<name>@123`):

- `hariharant` / `hariharant@123`
- `nazur` / `nazur@123`
- `sam` / `sam@123`

That name is what the firewall dashboard shows under **Requested by**. Use **Log out** to return to the sign-in screen.

The UI calls `http://127.0.0.1:8765` by default. Override with:

```bash
python -m agent_chat --agent-url http://127.0.0.1:8765 --port 3000
```

or set `TOOL_AGENT_URL`.
