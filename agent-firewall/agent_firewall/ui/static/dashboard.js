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

function riskBadge(level) {
  const cls = (level || "medium").toLowerCase();
  return `<span class="badge ${cls}">${cls}</span>`;
}

function remainingSeconds(item) {
  if (!item.requested_at) return null;
  const start = Date.parse(item.requested_at);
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

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderPending(items) {
  const root = document.getElementById("pending-list");
  const pending = items.filter((i) => i.status === "pending");
  if (!pending.length) {
    root.innerHTML = `<div class="empty">No pending approvals right now.</div>`;
    return;
  }
  root.innerHTML = pending
    .map((item) => {
      const left = remainingSeconds(item);
      return `
      <article class="card" data-id="${item.id}">
        <div class="card-head">
          <div>
            <h3>${escapeHtml(item.tool_name)}</h3>
            <div class="meta">
              <span>Request #${item.id} · rule <strong>${escapeHtml(item.matched_rule)}</strong></span>
              <span>Requested by ${escapeHtml(item.requested_by)}</span>
              <span>Time left: ${formatRemaining(left)}</span>
            </div>
          </div>
          ${riskBadge(item.risk_level)}
        </div>
        <pre class="payload">${escapeHtml(JSON.stringify(item.payload, null, 2))}</pre>
        <div class="actions">
          <label>Reason (optional)
            <input id="reason-${item.id}" placeholder="Why approve or reject?" />
          </label>
          <button class="btn primary" data-action="approved" data-id="${item.id}">Approve</button>
          <button class="btn danger" data-action="rejected" data-id="${item.id}">Reject</button>
        </div>
      </article>`;
    })
    .join("");
}

function renderAudit(rows) {
  const tbody = document.querySelector("#audit-table tbody");
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="muted">No audit entries yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map(
      (r) => `
      <tr>
        <td>${escapeHtml(r.timestamp || "")}</td>
        <td><strong>${escapeHtml(r.decision)}</strong></td>
        <td>${escapeHtml(r.tool_name)}</td>
        <td>${escapeHtml(r.requested_by || "")}</td>
        <td>${escapeHtml(r.decided_by || "—")}</td>
        <td>${escapeHtml(r.matched_rule || "")}</td>
      </tr>`
    )
    .join("");
}

async function decide(id, status) {
  const reasonInput = document.getElementById(`reason-${id}`);
  const reason = reasonInput ? reasonInput.value : "";
  await api(`/api/decide/${id}`, {
    method: "POST",
    body: JSON.stringify({ status, reason: reason || null }),
  });
  await refresh();
}

async function refresh() {
  const [pending, audit] = await Promise.all([
    api("/api/pending"),
    api("/api/audit"),
  ]);
  renderPending(pending);
  renderAudit(audit);
}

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

refresh();
setInterval(refresh, 2000);
