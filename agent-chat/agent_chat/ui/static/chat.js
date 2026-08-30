const AGENT_URL = String(window.AGENT_URL || "http://127.0.0.1:8765").replace(/\/$/, "");
const TOKEN_KEY = "agentChatToken";
const USER_KEY = "agentChatUser";
const SESSION_KEY = "agentChatSessionId";

const SUGGESTIONS = [
  "What is the balance for ACC-1001?",
  "Pay 500 to vendor_a",
  "Pay 1500 to vendor_b",
  "Email alice@example.com that the invoice is paid",
  "Delete user alice",
  "Transfer all funds from ACC-1001 to ACC-2002",
];

const loginScreen = document.getElementById("login-screen");
const chatScreen = document.getElementById("chat-screen");
const loginForm = document.getElementById("login-form");
const loginUsername = document.getElementById("login-username");
const loginPassword = document.getElementById("login-password");
const loginSubmit = document.getElementById("login-submit");
const loginError = document.getElementById("login-error");
const loginHint = document.getElementById("login-hint");
const signedIn = document.getElementById("signed-in");
const logoutBtn = document.getElementById("logout");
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

let sessionId = sessionStorage.getItem(SESSION_KEY) || "";
let authToken = sessionStorage.getItem(TOKEN_KEY) || "";
let username = sessionStorage.getItem(USER_KEY) || "";
let busy = false;

function authHeaders(extra) {
  const headers = extra ? { ...extra } : {};
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  return headers;
}

function showLoginError(text) {
  loginError.hidden = !text;
  loginError.textContent = text || "";
}

function showLogin() {
  loginScreen.classList.add("is-visible");
  chatScreen.classList.remove("is-visible");
  loginUsername.focus();
}

function showChat() {
  loginScreen.classList.remove("is-visible");
  chatScreen.classList.add("is-visible");
  signedIn.textContent = username;
  promptEl.focus();
}

function clearSession() {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
  sessionStorage.removeItem(SESSION_KEY);
  authToken = "";
  username = "";
  sessionId = "";
}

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
    hint.textContent = `Signed in as ${username} · ${AGENT_URL}`;
    if (Array.isArray(info.users) && info.users.length) {
      loginHint.textContent = `Demo users: ${info.users.join(", ")} — password is name@123.`;
    }
    return true;
  } catch (err) {
    setStatus("bad", "Offline");
    modelLine.textContent = `Cannot reach ${AGENT_URL}`;
    hint.textContent = "Start tool-agent with: python -m tool_agent serve";
    return false;
  }
}

async function restoreSession() {
  if (!authToken) {
    showLogin();
    return;
  }
  try {
    const res = await fetch(`${AGENT_URL}/api/auth/me`, { headers: authHeaders() });
    if (!res.ok) throw new Error("expired");
    const me = await res.json();
    username = me.username || username;
    sessionStorage.setItem(USER_KEY, username);
    showChat();
    await refreshInfo();
  } catch {
    clearSession();
    showLogin();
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
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({
        message,
        session_id: sessionId || null,
      }),
    });
    const payload = await res.json().catch(() => ({}));
    if (res.status === 401) {
      thinking.className = "bubble error";
      thinking.textContent = "Session expired. Sign in again.";
      clearSession();
      showLogin();
      return;
    }
    if (!res.ok) {
      const detail = payload.detail || payload.error || `HTTP ${res.status}`;
      thinking.className = "bubble error";
      thinking.textContent = String(detail);
      return;
    }
    sessionId = payload.session_id || sessionId;
    if (sessionId) sessionStorage.setItem(SESSION_KEY, sessionId);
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
    if (chatScreen.classList.contains("is-visible")) promptEl.focus();
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  showLoginError("");
  loginSubmit.disabled = true;
  try {
    const res = await fetch(`${AGENT_URL}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: loginUsername.value.trim(),
        password: loginPassword.value,
      }),
    });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) {
      showLoginError(payload.detail || "Invalid username or password");
      return;
    }
    authToken = payload.token;
    username = payload.username;
    sessionStorage.setItem(TOKEN_KEY, authToken);
    sessionStorage.setItem(USER_KEY, username);
    loginPassword.value = "";
    showChat();
    await refreshInfo();
  } catch (err) {
    showLoginError(`Cannot reach tool-agent at ${AGENT_URL}. Start it with: python -m tool_agent serve`);
  } finally {
    loginSubmit.disabled = false;
  }
});

logoutBtn.addEventListener("click", () => {
  const headers = authHeaders();
  clearSession();
  showLoginError("");
  fetch(`${AGENT_URL}/api/auth/logout`, { method: "POST", headers }).catch(() => {});
  window.location.reload();
});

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
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ session_id: sessionId }),
      });
    } catch {
      /* ignore */
    }
  }
  sessionStorage.removeItem(SESSION_KEY);
  sessionId = "";
  window.location.reload();
});

restoreSession();
