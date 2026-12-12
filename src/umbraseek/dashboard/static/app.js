/* Umbraseek dashboard client.
   All state comes from the API. No search logic lives here. */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const TOKEN = new URLSearchParams(location.search).get("token") || "";
const VIEWS = ["overview", "new", "results", "providers", "logs", "settings"];

let currentSession = null;
let activeJob = null;

function api(path, opts = {}) {
  const headers = { "content-type": "application/json", ...(opts.headers || {}) };
  if (TOKEN) headers["x-umbraseek-token"] = TOKEN;
  return fetch(path, { ...opts, headers }).then(async (r) => {
    if (!r.ok) {
      const text = await r.text();
      let detail = text;
      try { detail = JSON.parse(text).detail || text; } catch (_) {}
      throw new Error(detail || r.statusText);
    }
    return r.status === 204 ? null : r.json();
  });
}

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.hidden = true; }, 3500);
}

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function fmtTime(ts) {
  if (!ts) return "";
  return new Date(ts * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function badgeClass(state) {
  if (["completed", "operational", "reachable", "valid"].includes(state)) return "ok";
  if (["running", "degraded", "redirect", "temporarily_unavailable", "peripheral"].includes(state)) return "warn";
  if (["failed", "unavailable", "connection_timeout", "connection_refused", "http_error", "checksum_failure"].includes(state)) return "bad";
  return "";
}

/* ---- routing ---------------------------------------------------------- */

function route() {
  const hash = location.hash.replace(/^#\/?/, "").split("?")[0] || "overview";
  const view = VIEWS.includes(hash) ? hash : "overview";
  VIEWS.forEach((v) => { $(`#view-${v}`).hidden = v !== view; });
  $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.view === view));
  if (view === "overview") loadOverview();
  if (view === "new") loadNewResearch();
  if (view === "results") loadResults();
  if (view === "providers") loadProviders();
  if (view === "logs") loadLogs();
  if (view === "settings") loadSettings();
}

window.addEventListener("hashchange", route);

/* ---- connection health ------------------------------------------------ */

async function checkHealth() {
  const conn = $("#conn");
  try {
    const health = await api("/api/health");
    conn.querySelector(".dot").className = "dot " + (health.status === "ok" ? "ok" : "bad");
    $("#conn-text").textContent = `local · ${health.version}`;
  } catch (err) {
    conn.querySelector(".dot").className = "dot bad";
    $("#conn-text").textContent = "offline";
  }
}

/* ---- overview --------------------------------------------------------- */

async function loadOverview() {
  const [health, sessions] = await Promise.all([
    api("/api/health").catch(() => null),
    api("/api/sessions?limit=20").catch(() => []),
  ]);
  const counts = health?.counts || {};
  $("#stats").innerHTML = [
    ["sessions", counts.sessions ?? 0],
    ["results", counts.results ?? 0],
    ["checks", counts.verification ?? 0],
    ["crawled pages", counts.crawl_nodes ?? 0],
  ].map(([k, n]) => `<div class="stat"><span class="n">${n}</span><span class="k">${k}</span></div>`).join("");

  if (!sessions.length) {
    $("#sessions").innerHTML = `<div class="empty">No sessions yet. Start with <a href="#/new">New research</a>.</div>`;
    return;
  }
  $("#sessions").innerHTML = `
    <table>
      <thead><tr><th>Session</th><th>Topic</th><th>Status</th><th>Results</th><th>Started</th></tr></thead>
      <tbody>
        ${sessions.map((s) => `
          <tr data-session="${esc(s.id)}" style="cursor:pointer">
            <td class="cell-mono">${esc(s.id)}</td>
            <td>${esc(s.topic)}</td>
            <td><span class="badge ${badgeClass(s.status)}">${esc(s.status)}</span></td>
            <td class="cell-mono">${s.counts?.total ?? 0}</td>
            <td class="cell-mono">${fmtTime(s.started_at)}</td>
          </tr>`).join("")}
      </tbody>
    </table>`;
  $$("#sessions tr[data-session]").forEach((row) => {
    row.addEventListener("click", () => {
      location.hash = "#/results";
      setTimeout(() => {
        $("#session-select").value = row.dataset.session;
        loadResults(row.dataset.session);
      }, 50);
    });
  });
}

/* ---- new research ----------------------------------------------------- */

let providersCache = [];

async function loadNewResearch() {
  const [providers] = await Promise.all([api("/api/providers").catch(() => [])]);
  providersCache = providers;
  $("#provider-choices").innerHTML = providers.map((p) => `
    <label><input type="checkbox" value="${esc(p.name)}" ${p.enabled ? "checked" : ""}>
      ${esc(p.name)}${p.requires_tor ? " <span class=\"hint\">(tor)</span>" : ""}</label>`).join("");
}

$("#gen-variations")?.addEventListener("click", async () => {
  const topic = $("#topic").value.trim();
  if (!topic) return toast("enter a topic first");
  $("#variation-hint").textContent = "generating";
  try {
    const data = await api("/api/topic/variations", {
      method: "POST",
      body: JSON.stringify({ topic, max_variations: 24, include_questions: true }),
    });
    $("#variation-hint").textContent = `${data.variations.length} variations`;
    $("#variation-list").innerHTML = data.variations.map((v) => `
      <label class="variation">
        <input type="checkbox" checked data-text="${esc(v.text)}">
        <span><span class="text">${esc(v.text)}</span>
          <span class="why"><span class="cat">${esc(v.category)}</span>${esc(v.rationale)}</span></span>
      </label>`).join("");
  } catch (err) {
    $("#variation-hint").textContent = "failed";
    toast(err.message);
  }
});

$("#search-form")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const topic = String(form.get("topic") || "").trim();
  if (!topic) return;
  const variations = $$("#variation-list input:checked").map((el) => el.dataset.text);
  const providers = $$("#provider-choices input:checked").map((el) => el.value);
  const limit = Number(form.get("limit") || 10);
  const verify = Boolean(form.get("verify"));
  const startBtn = event.target.querySelector("button[type=submit]");
  startBtn.disabled = true;
  try {
    const { job_id } = await api("/api/search", {
      method: "POST",
      body: JSON.stringify({ topic, variations, providers, limit, verify }),
    });
    startJob(job_id, topic);
  } catch (err) {
    toast(err.message);
  } finally {
    startBtn.disabled = false;
  }
});

function startJob(jobId, topic) {
  activeJob = jobId;
  const panel = $("#job");
  panel.hidden = false;
  $("#job-title").textContent = topic;
  $("#job-state").textContent = "running";
  $("#job-state").className = "badge warn";
  $("#job-log").innerHTML = "";
  $("#job-foot").textContent = "";
  $("#cancel-job").disabled = false;

  const es = new EventSource(`/api/jobs/${encodeURIComponent(jobId)}/events${TOKEN ? `?token=${encodeURIComponent(TOKEN)}` : ""}`);
  const log = $("#job-log");

  const add = (cls, text) => {
    const div = document.createElement("div");
    div.className = cls;
    div.textContent = text;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
  };

  es.onmessage = (message) => {
    const event = JSON.parse(message.data);
    switch (event.kind) {
      case "stage_replay":
        add("stage", `▸ ${event.label} (${event.status})`);
        break;
      case "snapshot":
        renderFoot(event.summary);
        break;
      case "stage_started": add("stage", `▸ ${event.message}`); break;
      case "stage_finished": add("", `  ${event.message}${event.data?.elapsed ? ` (${event.data.elapsed}s)` : ""}`); break;
      case "result_found": add("", event.message); break;
      case "result_verified": add("result", event.message); break;
      case "warning": add("warn", `warning: ${event.message}`); break;
      case "error": add("error", `error: ${event.message}`); break;
      case "log": add("", event.message); break;
      case "job_finished": {
        const status = event.data?.summary?.status || "finished";
        $("#job-state").textContent = status;
        $("#job-state").className = "badge " + badgeClass(status);
        renderFoot(event.data?.summary);
        $("#cancel-job").disabled = true;
        es.close();
        if (status === "completed") toast("research complete");
        break;
      }
      default: break;
    }
  };
  es.onerror = () => {
    add("warn", "live stream closed");
    es.close();
  };
}

function renderFoot(summary) {
  if (!summary) return;
  const c = summary.counters || {};
  $("#job-foot").textContent =
    `${summary.status} · ${summary.elapsed}s · ${c.queries_sent || 0} queries · ` +
    `${c.results_unique || 0} unique · ${c.verified_reachable || 0} reachable · ` +
    `${c.verified_failed || 0} unreachable`;
}

$("#cancel-job")?.addEventListener("click", async () => {
  if (!activeJob) return;
  try {
    await api(`/api/jobs/${encodeURIComponent(activeJob)}/cancel`, { method: "POST" });
    toast("cancellation requested");
  } catch (err) {
    toast(err.message);
  }
});

/* ---- results ---------------------------------------------------------- */

async function loadResults(sessionId) {
  const sessions = await api("/api/sessions?limit=50").catch(() => []);
  const select = $("#session-select");
  if (!sessions.length) {
    $("#results").innerHTML = `<div class="empty">No sessions yet.</div>`;
    return;
  }
  const keep = sessionId || currentSession || select.value;
  select.innerHTML = sessions.map((s) =>
    `<option value="${esc(s.id)}">${esc(s.id)} · ${esc(s.topic)}</option>`).join("");
  select.value = sessions.some((s) => s.id === keep) ? keep : sessions[0].id;
  currentSession = select.value;
  const rows = await api(`/api/results?session=${encodeURIComponent(select.value)}&limit=300`).catch(() => []);
  renderResults(rows);
}

function renderResults(rows) {
  const filter = $("#result-filter").value;
  const shown = rows.filter((r) => {
    if (filter === "all") return true;
    const state = r.verification?.state;
    if (filter === "reachable") return state === "reachable";
    if (filter === "failed") return state && state !== "reachable" && state !== "skipped";
    if (filter === "unverified") return !state;
    return true;
  });
  if (!shown.length) {
    $("#results").innerHTML = `<div class="empty">No results for this view.</div>`;
    return;
  }
  $("#results").innerHTML = `
    <table>
      <thead><tr><th>Score</th><th>Category</th><th>Provider</th><th>Host</th><th>Title</th><th>Check</th></tr></thead>
      <tbody>
      ${shown.map((r) => `
        <tr>
          <td class="cell-mono">${(r.relevance_score || 0).toFixed(1)}</td>
          <td>${esc(r.category)}</td>
          <td>${esc(r.provider)}</td>
          <td class="cell-mono">${esc((r.host || "").slice(0, 40))}</td>
          <td>${esc((r.title || "").slice(0, 80))}</td>
          <td><span class="badge ${badgeClass(r.verification?.state)}">${esc(r.verification?.state || "unverified")}</span></td>
        </tr>`).join("")}
      </tbody>
    </table>`;
}

$("#session-select")?.addEventListener("change", (e) => loadResults(e.target.value));
$("#result-filter")?.addEventListener("change", () => loadResults(currentSession));
$("#export-json")?.addEventListener("click", async () => {
  if (!currentSession) return;
  try {
    const out = await api(`/api/export/${encodeURIComponent(currentSession)}/json`, { method: "POST" });
    toast(`exported to ${out.path}`);
  } catch (err) {
    toast(err.message);
  }
});

/* ---- providers -------------------------------------------------------- */

async function loadProviders() {
  const providers = await api("/api/providers").catch(() => []);
  if (!providers.length) {
    $("#providers").innerHTML = `<div class="empty">No providers registered.</div>`;
    return;
  }
  $("#providers").innerHTML = `
    <table>
      <thead><tr><th>Provider</th><th>Category</th><th>Health</th><th>Enabled</th><th>Notes</th><th></th></tr></thead>
      <tbody>
      ${providers.map((p) => `
        <tr>
          <td>${esc(p.display_name)}</td>
          <td class="cell-mono">${esc(p.category)}</td>
          <td><span class="badge ${badgeClass(p.health)}">${esc(p.health)}</span></td>
          <td>${p.enabled ? "yes" : "no"}</td>
          <td class="cell-mono">${esc((p.failure_reason || p.notes || "").slice(0, 70))}</td>
          <td><button class="ghost" data-toggle="${esc(p.name)}" data-enable="${p.enabled ? "false" : "true"}">
            ${p.enabled ? "disable" : "enable"}</button></td>
        </tr>`).join("")}
      </tbody>
    </table>`;
  $$("#providers button[data-toggle]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const action = btn.dataset.enable === "true" ? "enable" : "disable";
      try {
        await api(`/api/providers/${encodeURIComponent(btn.dataset.toggle)}/${action}`, { method: "POST" });
        loadProviders();
      } catch (err) {
        toast(err.message);
      }
    });
  });
}

/* ---- logs and settings ------------------------------------------------ */

async function loadLogs() {
  const events = await api("/api/logs?limit=120").catch(() => []);
  if (!events.length) {
    $("#logs").innerHTML = `<div class="empty">No log entries yet.</div>`;
    return;
  }
  $("#logs").innerHTML = events.map((e) =>
    `<div style="padding:.35rem 1rem;border-bottom:1px solid var(--border)">
      <span style="color:var(--muted)">${new Date(e.at * 1000).toLocaleTimeString()}</span>
      <span class="badge ${e.level === "error" ? "bad" : e.level === "warning" ? "warn" : ""}">${esc(e.level)}</span>
      <span>${esc(e.message)}</span></div>`).join("");
}

async function loadSettings() {
  const data = await api("/api/settings").catch(() => null);
  if (!data) {
    $("#settings").innerHTML = `<div class="empty">Settings unavailable.</div>`;
    return;
  }
  const rows = [
    ["storage root", data.home],
    ["database", data.db_path],
    ["tor mode", data.tor?.mode],
    ["socks proxy", `${data.tor?.socks_host}:${data.tor?.socks_port}`],
    ["provider timeout", `${data.search?.provider_timeout}s`],
    ["verification timeout", `${data.verify?.timeout}s`],
    ["max crawl depth", data.crawl?.max_depth],
    ["max crawl pages", data.crawl?.max_pages],
    ["telemetry", "none"],
  ];
  $("#settings").innerHTML = `<table><tbody>${rows.map(([k, v]) =>
    `<tr><th style="width:40%;background:transparent">${esc(k)}</th><td class="cell-mono">${esc(v)}</td></tr>`).join("")}</tbody></table>`;
}

/* ---- boot ------------------------------------------------------------- */

checkHealth();
setInterval(checkHealth, 30000);
route();
