const AGENT_URL = String(window.AGENT_URL || "http://127.0.0.1:8765").replace(/\/$/, "");

const SUGGESTIONS = [
  "What is the balance for ACC-1001?",
  "Pay 500 to vendor_a",
  "Pay 1500 to vendor_b",
  "Email alice@example.com that the invoice is paid",
  "Delete user alice",
  "Transfer all funds from ACC-1001 to ACC-2002",
];

const transcript = document.getElementById("transcript");
const welcome = document.getElementById("welcome");
const chips = document.getElementById("chips");
const form = document.getElementById("composer");
const promptEl = document.getElementById("prompt");
const sendBtn = document.getElementById("send");
const statusEl = document.getElementById("status");
const modelLine = document.getElementById("model-line");
const hint = document.getElementById("hint");
const newChatBtn = document.getElementById("new-chat");

let sessionId = sessionStorage.getItem("agentChatSessionId") || "";
let busy = false;

function setStatus(kind, text) {
  statusEl.className = `status ${kind}`;
  statusEl.textContent = text;
}

function hideWelcome() {
  if (welcome) welcome.remove();
}

function addBubble(role, text) {
  hideWelcome();
  const el = document.createElement("div");
  el.className = `bubble ${role}`;
  el.textContent = text;
  transcript.appendChild(el);
  transcript.scrollTop = transcript.scrollHeight;
  return el;
}

function addTools(names) {
  if (!names || !names.length) return;
  const row = document.createElement("div");
  row.className = "tools";
  names.forEach((name) => {
    const tag = document.createElement("span");
    tag.className = "tool-tag";
    tag.textContent = name;
    row.appendChild(tag);
  });
  transcript.appendChild(row);
  transcript.scrollTop = transcript.scrollHeight;
}

function resizePrompt() {
  promptEl.style.height = "auto";
  promptEl.style.height = `${Math.min(promptEl.scrollHeight, 128)}px`;
}

async function refreshInfo() {
  try {
    const res = await fetch(`${AGENT_URL}/api/info`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const info = await res.json();
    setStatus("ok", "Connected");
    modelLine.textContent = info.model || AGENT_URL;
    hint.textContent = `Server ${AGENT_URL}`;
    return true;
  } catch (err) {
    setStatus("bad", "Offline");
    modelLine.textContent = `Cannot reach ${AGENT_URL}`;
    hint.textContent = "Start tool-agent with: python -m tool_agent serve";
    return false;
  }
}

async function sendMessage(text) {
  const message = text.trim();
  if (!message || busy) return;
  busy = true;
  sendBtn.disabled = true;
  addBubble("user", message);
  promptEl.value = "";
  resizePrompt();
  const thinking = addBubble("assistant", "Thinking…");

  try {
    const res = await fetch(`${AGENT_URL}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        session_id: sessionId || null,
      }),
    });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = payload.detail || payload.error || `HTTP ${res.status}`;
      thinking.className = "bubble error";
      thinking.textContent = String(detail);
      return;
    }
    sessionId = payload.session_id || sessionId;
    if (sessionId) sessionStorage.setItem("agentChatSessionId", sessionId);
    thinking.textContent = payload.reply || "(empty reply)";
    addTools(payload.tools_used);
    setStatus("ok", "Connected");
  } catch (err) {
    thinking.className = "bubble error";
    thinking.textContent = `Could not reach tool-agent at ${AGENT_URL}. ${err.message || err}`;
    setStatus("bad", "Offline");
  } finally {
    busy = false;
    sendBtn.disabled = false;
    promptEl.focus();
  }
}

SUGGESTIONS.forEach((text) => {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "chip";
  button.textContent = text;
  button.addEventListener("click", () => sendMessage(text));
  chips.appendChild(button);
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage(promptEl.value);
});

promptEl.addEventListener("input", resizePrompt);
promptEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage(promptEl.value);
  }
});

newChatBtn.addEventListener("click", async () => {
  if (sessionId) {
    try {
      await fetch(`${AGENT_URL}/api/chat/reset`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId }),
      });
    } catch {
      /* ignore */
    }
  }
  sessionStorage.removeItem("agentChatSessionId");
  sessionId = "";
  window.location.reload();
});

refreshInfo();
promptEl.focus();
