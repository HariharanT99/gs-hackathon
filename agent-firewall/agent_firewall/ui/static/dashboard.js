async function api(path, options = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (res.status === 401) {
    window.location.href = "/login";
    throw new Error("Unauthorized");
  }
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || res.statusText);
  }
  if (res.status === 204) return null;
  return res.json();
}

/** Preserve typed reasons across auto-refresh re-renders. */
const reasonDrafts = new Map();

function guardBadges(payload) {
  const scan = payload && payload.guard_scan;
  if (!scan) return "";
  const parts = [];

  // Injection score badge
  const inj = scan.injection;
  if (inj && typeof inj.score === "number" && inj.score > 0) {
    const pct = Math.round(inj.score * 100);
    const cls = inj.score >= 0.8 ? "high" : inj.score >= 0.5 ? "medium" : "low";
    parts.push(`<span class="badge ${cls}" title="Injection score: ${pct}%">⚠ Injection ${pct}%</span>`);
  }

  // PII detection tags
  const pii = scan.pii;
  if (pii && typeof pii === "object") {
    const types = new Set();
    for (const [field, fieldTypes] of Object.entries(pii)) {
      if (Array.isArray(fieldTypes)) fieldTypes.forEach((t) => types.add(t));
    }
    if (types.size > 0) {
      parts.push(`<span class="badge medium" title="PII detected">🔒 PII: ${[...types].join(", ")}</span>`);
    }
  }

  return parts.length ? `<div class="guard-badges">${parts.join(" ")}</div>` : "";
}

function riskBadge(level) {
  const cls = (level || "medium").toLowerCase();
  return `<span class="badge ${cls}">${cls}</span>`;
}

function decisionBadge(decision) {
  const cls = String(decision || "")
    .toLowerCase()
    .replace(/[^a-z0-9_]/g, "");
  return `<span class="decision ${cls}">${escapeHtml(decision || "")}</span>`;
}

function parseServerDate(iso) {
  if (!iso) return NaN;
  let text = String(iso).trim();
  // SQLite/SQLAlchemy often return naive UTC (no Z). Treat that as UTC.
  if (!/[zZ]$|[+-]\d{2}:?\d{2}$/.test(text)) {
    text = text.replace(" ", "T");
    text += "Z";
  }
  return Date.parse(text);
}

function remainingSeconds(item) {
  if (!item.requested_at) return null;
  const start = parseServerDate(item.requested_at);
  if (Number.isNaN(start)) return null;
  const deadline = start + (item.timeout_seconds || 0) * 1000;
  return Math.max(0, Math.floor((deadline - Date.now()) / 1000));
}

function formatRemaining(secs) {
  if (secs == null) return "—";
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  return `${m}m ${s}s`;
}

function formatDateTime(iso) {
  if (!iso) return "—";
  const ms = parseServerDate(iso);
  if (Number.isNaN(ms)) return String(iso);
  const d = new Date(ms);
  const pad = (n) => String(n).padStart(2, "0");
  let hours = d.getHours();
  const ampm = hours >= 12 ? "PM" : "AM";
  hours = hours % 12;
  if (hours === 0) hours = 12;
  return (
    `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ` +
    `${pad(hours)}:${pad(d.getMinutes())}:${pad(d.getSeconds())} ${ampm}`
  );
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function captureReasonDrafts() {
  document.querySelectorAll("input[data-reason-id]").forEach((input) => {
    reasonDrafts.set(String(input.dataset.reasonId), input.value);
  });
}

function restoreFocus(activeId, selectionStart, selectionEnd) {
  if (!activeId) return;
  const el = document.getElementById(activeId);
  if (!el) return;
  el.focus();
  if (typeof selectionStart === "number" && typeof selectionEnd === "number") {
    try {
      el.setSelectionRange(selectionStart, selectionEnd);
    } catch (_) {
      /* ignore non-text inputs */
    }
  }
}

function pendingSignature(items) {
  return items
    .filter((i) => i.status === "pending")
    .map((i) => `${i.id}:${i.timeout_seconds}:${i.requested_at}`)
    .sort()
    .join("|");
}

let lastPendingSignature = null;

function updateCountdowns(items) {
  items
    .filter((i) => i.status === "pending")
    .forEach((item) => {
      const el = document.querySelector(`[data-countdown-id="${item.id}"]`);
      if (el) el.textContent = `Time left: ${formatRemaining(remainingSeconds(item))}`;
    });
}

function renderPending(items, { force = false } = {}) {
  const root = document.getElementById("pending-list");
  const pending = items.filter((i) => i.status === "pending");
  const signature = pendingSignature(items);

  if (!force && signature === lastPendingSignature && pending.length > 0) {
    updateCountdowns(items);
    return;
  }
  lastPendingSignature = signature;

  const active = document.activeElement;
  const activeId = active && active.id ? active.id : null;
  const selectionStart = active && "selectionStart" in active ? active.selectionStart : null;
  const selectionEnd = active && "selectionEnd" in active ? active.selectionEnd : null;
  captureReasonDrafts();

  if (!pending.length) {
    root.innerHTML = `<div class="empty">No pending approvals right now.</div>`;
    return;
  }

  root.innerHTML = pending
    .map((item) => {
      const left = remainingSeconds(item);
      const draft = reasonDrafts.has(String(item.id))
        ? reasonDrafts.get(String(item.id))
        : "";
      return `
      <article class="card" data-id="${item.id}">
        <div class="card-head">
          <div>
            <h3>${escapeHtml(item.tool_name)}</h3>
            <div class="meta">
              <span>Request #${item.id} · rule <strong>${escapeHtml(item.matched_rule)}</strong></span>
              <span>Requested by ${escapeHtml(item.requested_by)}</span>
              <span data-countdown-id="${item.id}">Time left: ${formatRemaining(left)}</span>
            </div>
          </div>
          ${riskBadge(item.risk_level)}
        </div>
        ${guardBadges(item.payload)}
        <pre class="payload">${escapeHtml(JSON.stringify(item.payload, null, 2))}</pre>
        <div class="actions">
          <label>Reason (optional)
            <input id="reason-${item.id}" data-reason-id="${item.id}"
              placeholder="Why approve or reject?" value="${escapeHtml(draft)}" />
          </label>
          <button class="btn primary" data-action="approved" data-id="${item.id}">Approve</button>
          <button class="btn danger" data-action="rejected" data-id="${item.id}">Reject</button>
        </div>
      </article>`;
    })
    .join("");

  restoreFocus(activeId, selectionStart, selectionEnd);
}

function getDateFilterBounds() {
  const fromEl = document.getElementById("audit-from");
  const toEl = document.getElementById("audit-to");
  const fromVal = fromEl && fromEl.value ? fromEl.value : "";
  const toVal = toEl && toEl.value ? toEl.value : "";
  // Apply range filter only when both dates are set.
  if (!fromVal || !toVal) {
    return { fromIso: null, toIso: null };
  }
  return {
    fromIso: new Date(`${fromVal}T00:00:00`).toISOString(),
    toIso: new Date(`${toVal}T23:59:59.999`).toISOString(),
  };
}

function syncDateConstraints() {
  const fromEl = document.getElementById("audit-from");
  const toEl = document.getElementById("audit-to");
  if (!fromEl || !toEl) return;

  const fromVal = fromEl.value;
  const toVal = toEl.value;

  toEl.min = fromVal || "";
  fromEl.max = toVal || "";

  if (fromVal && toVal && toVal < fromVal) {
    // Keep range valid: clamp the field that was last edited when possible.
    if (document.activeElement === toEl) {
      toEl.value = fromVal;
    } else {
      fromEl.value = toVal;
    }
    toEl.min = fromEl.value || "";
    fromEl.max = toEl.value || "";
  }
}

function onAuditDateChange() {
  syncDateConstraints();
  const fromEl = document.getElementById("audit-from");
  const toEl = document.getElementById("audit-to");
  const fromVal = fromEl && fromEl.value;
  const toVal = toEl && toEl.value;
  // Auto-apply when both are chosen, or when cleared back to empty.
  if ((fromVal && toVal) || (!fromVal && !toVal)) {
    refresh();
  }
}

function formatPayloadValue(value) {
  if (value == null) return "—";
  if (typeof value === "object") {
    try {
      return JSON.stringify(value);
    } catch (_) {
      return String(value);
    }
  }
  return String(value);
}

function renderPayloadCell(payload) {
  if (payload == null || (typeof payload === "object" && !Object.keys(payload).length)) {
    return "—";
  }
  if (typeof payload !== "object" || Array.isArray(payload)) {
    return `<code>${escapeHtml(formatPayloadValue(payload))}</code>`;
  }
  const rows = Object.entries(payload)
    .map(
      ([key, value]) => `
      <div>
        <dt>${escapeHtml(key)}</dt>
        <dd>${escapeHtml(formatPayloadValue(value))}</dd>
      </div>`
    )
    .join("");
  return `<dl class="payload-kv">${rows}</dl>`;
}

function renderAudit(rows) {
  const tbody = document.querySelector("#audit-table tbody");
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="muted">No audit entries yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map(
      (r) => `
      <tr>
        <td>${escapeHtml(formatDateTime(r.timestamp))}</td>
        <td>${decisionBadge(r.decision)}</td>
        <td>${escapeHtml(r.tool_name)}</td>
        <td class="payload-cell">${renderPayloadCell(r.payload)}</td>
        <td class="cell-clip" title="${escapeHtml(r.requested_by || "")}">${escapeHtml(r.requested_by || "")}</td>
        <td>${escapeHtml(r.decided_by || "—")}</td>
        <td>${escapeHtml(r.matched_rule || "")}</td>
        <td>${escapeHtml(r.reason || "—")}</td>
      </tr>`
    )
    .join("");
}

async function decide(id, status) {
  const reasonInput = document.getElementById(`reason-${id}`);
  const reason = reasonInput ? reasonInput.value : reasonDrafts.get(String(id)) || "";
  await api(`/api/decide/${id}`, {
    method: "POST",
    body: JSON.stringify({ status, reason: reason || null }),
  });
  reasonDrafts.delete(String(id));
  lastPendingSignature = null;
  await refresh({ forcePending: true });
}

async function refresh({ forcePending = false } = {}) {
  const { fromIso, toIso } = getDateFilterBounds();
  const params = new URLSearchParams();
  if (fromIso) params.set("from", fromIso);
  if (toIso) params.set("to", toIso);
  const auditUrl = params.toString() ? `/api/audit?${params}` : "/api/audit";

  const [pending, audit] = await Promise.all([api("/api/pending"), api(auditUrl)]);
  renderPending(pending, { force: forcePending });
  renderAudit(audit);
}

document.getElementById("pending-list").addEventListener("input", (event) => {
  const input = event.target.closest("input[data-reason-id]");
  if (!input) return;
  reasonDrafts.set(String(input.dataset.reasonId), input.value);
});

document.getElementById("pending-list").addEventListener("click", async (event) => {
  const btn = event.target.closest("button[data-action]");
  if (!btn) return;
  btn.disabled = true;
  try {
    await decide(btn.dataset.id, btn.dataset.action);
  } catch (err) {
    alert(err.message || String(err));
    btn.disabled = false;
  }
});

const fromEl = document.getElementById("audit-from");
const toEl = document.getElementById("audit-to");
const clearBtn = document.getElementById("audit-clear");

if (fromEl) fromEl.addEventListener("change", onAuditDateChange);
if (toEl) toEl.addEventListener("change", onAuditDateChange);

if (clearBtn) {
  clearBtn.addEventListener("click", () => {
    if (fromEl) fromEl.value = "";
    if (toEl) toEl.value = "";
    if (fromEl) fromEl.max = "";
    if (toEl) toEl.min = "";
    refresh();
  });
}

refresh();
setInterval(() => refresh(), 2000);
