// Atlas window. All text from the AI, MCP servers and settings is inserted with textContent, never as HTML.
"use strict";

const $ = (id) => document.getElementById(id);

async function api(path, opts = {}) {
  const init = { method: opts.method || "GET", headers: { "x-atlas-client": "1" } };
  if (opts.body !== undefined) {
    init.headers["content-type"] = "application/json";
    init.body = JSON.stringify(opts.body);
  }
  const r = await fetch(path, init);
  let data = null;
  try { data = await r.json(); } catch { /* empty */ }
  if (!r.ok) {
    let detail = data && data.detail;
    if (Array.isArray(detail)) detail = detail.map((d) => d.msg).join("; ");
    throw new Error(detail || `Error ${r.status}`);
  }
  return data;
}

function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const c of children) if (c !== null && c !== undefined) e.append(c);
  return e;
}

// ------------------------------------------------------------------ navigation
let page = "chat";
function show(p) {
  page = p;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.page === p));
  document.querySelectorAll(".page").forEach((s) => s.classList.toggle("hidden", s.id !== `page-${p}`));
  if (p === "mcp") loadMcp();
  if (p === "settings") loadSettings();
  if (p === "activity") loadActivity();
  if (p === "approvals") pollApprovals();
}
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => show(t.dataset.page)));

// ------------------------------------------------------------------ status
let settings = null;
async function refreshStatus() {
  try {
    settings = await api("/api/settings");
    $("brand-name").textContent = settings.assistant_name;
    document.title = settings.assistant_name;
    $("brand-status").textContent = settings.active_provider ? "Online" : "Needs an AI key";
    $("setup").classList.toggle("hidden", !!settings.active_provider);
    $("model-note").textContent = settings.active_provider ? `Thinking with ${settings.active_model}` : "";
    fillProviders($("setup-provider"), false);
    updateSetupLink();
  } catch {
    $("brand-status").textContent = "Offline";
  }
}

function fillProviders(select, withAuto) {
  const keep = select.value;
  select.replaceChildren();
  if (withAuto) select.append(el("option", { value: "", text: "Automatic (first with a key)" }));
  for (const p of settings.providers) select.append(el("option", { value: p.id, text: p.label }));
  if (keep) select.value = keep;
}
function updateSetupLink() {
  const p = settings && settings.providers.find((x) => x.id === $("setup-provider").value);
  if (p) $("setup-link").href = p.key_url;
}
$("setup-provider").addEventListener("change", updateSetupLink);
$("setup-save").addEventListener("click", async () => {
  $("setup-error").classList.add("hidden");
  try {
    await api("/api/keys", { method: "POST", body: { provider: $("setup-provider").value, key: $("setup-key").value.trim() } });
    $("setup-key").value = "";
    await refreshStatus();
  } catch (e) {
    $("setup-error").textContent = e.message;
    $("setup-error").classList.remove("hidden");
  }
});

// ------------------------------------------------------------------ chat
function addMessage(role, text, tools) {
  const m = el("div", { class: `msg ${role}`, text });
  if (tools && tools.length) {
    m.append(el("div", { class: "tools", text: "Used: " + tools.map((t) => `${t.tool}${t.ok ? "" : " (failed or not allowed)"}`).join(", ") }));
  }
  $("messages").append(m);
  $("messages").scrollTop = $("messages").scrollHeight;
  return m;
}

async function loadTranscript() {
  try {
    const t = await api("/api/chat");
    $("messages").replaceChildren();
    for (const m of t.messages) addMessage(m.role, m.text, m.tools);
  } catch { /* offline */ }
}

let busy = false;
async function send(text) {
  if (!text.trim() || busy) return;
  busy = true;
  $("send").disabled = true;
  addMessage("user", text);
  const wait = addMessage("assistant thinking", "Thinking…");
  try {
    const r = await api("/api/chat", { method: "POST", body: { text } });
    wait.remove();
    addMessage("assistant", r.answer, r.tools);
    if ($("speak").checked) speak(r.answer);
  } catch (e) {
    wait.remove();
    addMessage("error", e.message);
  } finally {
    busy = false;
    $("send").disabled = false;
    $("pending-inline").replaceChildren();
  }
}
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  const t = $("input").value;
  $("input").value = "";
  send(t);
});
$("input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    $("composer").requestSubmit();
  }
});
$("new-chat").addEventListener("click", async () => {
  await api("/api/chat/reset", { method: "POST" });
  $("messages").replaceChildren();
});

// ------------------------------------------------------------------ voice (the browser's own speech support)
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
if (!Recognition) {
  $("mic").disabled = true;
  $("mic").title = "Speech input is not available in this browser";
}
const VOICE_OK = "atlas.voice.consent";
$("mic").addEventListener("click", () => {
  if (!Recognition) return;
  let agreed = false;
  try { agreed = localStorage.getItem(VOICE_OK) === "1"; } catch { /* storage unavailable */ }
  if (!agreed) {
    if (!confirm("Speech input uses your browser's speech recognition. In Edge and Chrome, what you say is sent to " +
                 "Microsoft's or Google's online speech service to be turned into text. Atlas itself does not keep " +
                 "recordings.\n\nTurn on speech input?")) return;
    try { localStorage.setItem(VOICE_OK, "1"); } catch { /* ask again next time */ }
  }
  if (rec) { rec.stop(); return; }
  rec = new Recognition();
  rec.lang = navigator.language || "en-US";
  rec.interimResults = false;
  rec.onresult = (e) => {
    const said = Array.from(e.results).map((r) => r[0].transcript).join(" ");
    $("input").value = said;
    send(said);
    $("input").value = "";
  };
  rec.onend = () => { rec = null; $("mic").classList.remove("listening"); };
  rec.onerror = () => { rec = null; $("mic").classList.remove("listening"); };
  $("mic").classList.add("listening");
  rec.start();
});
function speak(text) {
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(new SpeechSynthesisUtterance(text.slice(0, 2000)));
}
$("speak").addEventListener("change", () => {
  api("/api/settings", { method: "POST", body: { voice_replies: $("speak").checked } }).catch(() => {});
});

// ------------------------------------------------------------------ permissions
function approvalCard(a) {
  const decide = async (allow) => {
    try { await api(`/api/approvals/${a.id}`, { method: "POST", body: { allow } }); } catch { /* already decided */ }
    pollApprovals();
  };
  return el("div", { class: "approval" },
    el("strong", { text: a.explain }),
    el("pre", { text: JSON.stringify(a.arguments, null, 2) }),
    el("div", { class: "row" },
      el("button", { class: "primary", text: "Allow once", onclick: () => decide(true) }),
      el("button", { class: "danger", text: "Don't allow", onclick: () => decide(false) }),
      el("span", { class: "muted small", text: `Risk: ${a.risk}. Waits up to 5 minutes, then counts as no.` })));
}
let lastPending = "";
async function pollApprovals() {
  let list = [];
  try { list = await api("/api/approvals"); } catch { return; }
  const sig = list.map((a) => a.id).join(",");
  $("badge").textContent = String(list.length);
  $("badge").classList.toggle("hidden", list.length === 0);
  $("approvals-empty").classList.toggle("hidden", list.length > 0);
  if (sig === lastPending) return;
  lastPending = sig;
  $("approvals-list").replaceChildren(...list.map(approvalCard));
  $("pending-inline").replaceChildren(...list.map(approvalCard));
  if (list.length && $("speak").checked) speak("I need your permission for something.");
}

// ------------------------------------------------------------------ MCP servers
function serverRow(s) {
  const on = s.enabled !== false;
  const where = s.url || [s.command, ...(s.args || [])].join(" ");
  const flt = s.toolFilter || {};
  const report = el("ul", { class: "checks" });
  const doctor = async (probe) => {
    if (probe && s.transport === "stdio" && !confirm(`Probe ${s.name}? This starts its program on this computer.`)) return;
    report.replaceChildren(el("li", { class: "muted", text: probe ? "Connecting…" : "Checking…" }));
    try {
      const r = await api(`/api/mcp/servers/${encodeURIComponent(s.name)}/doctor?probe=${probe}`, { method: "POST" });
      report.replaceChildren(...r.checks.map((c) => el("li", {},
        el("span", { class: c.ok === true ? "ok" : c.ok === false ? "fail" : "warn", text: c.ok === true ? "✓ " : c.ok === false ? "✗ " : "! " }),
        `${c.check}: ${c.detail}`)));
    } catch (e) {
      report.replaceChildren(el("li", { class: "fail", text: e.message }));
    }
  };
  return el("div", { class: "server" },
    el("div", { class: "row" },
      el("strong", { text: s.name }), el("span", { class: "muted small", text: s.transport }),
      el("span", { class: on ? "ok small" : "warn small", text: on ? "on" : "off" }),
      el("span", { class: "grow" }),
      el("button", { text: "Doctor", onclick: () => doctor(false) }),
      el("button", { text: "Probe", disabled: on ? null : "", onclick: () => doctor(true) }),
      el("button", { text: on ? "Turn off" : "Turn on", onclick: async () => {
        renderMcp(await api(`/api/mcp/servers/${encodeURIComponent(s.name)}/enabled`, { method: "POST", body: { enabled: !on } }));
      } }),
      el("button", { class: "danger", text: "Remove", onclick: async () => {
        if (confirm(`Remove ${s.name}?`)) renderMcp(await api(`/api/mcp/servers/${encodeURIComponent(s.name)}`, { method: "DELETE" }));
      } })),
    el("div", { class: "where", text: where }),
    (flt.include && flt.include.length) || (flt.exclude && flt.exclude.length)
      ? el("div", { class: "small", text: [flt.include && flt.include.length ? `Only: ${flt.include.join(", ")}` : "", flt.exclude && flt.exclude.length ? `Never: ${flt.exclude.join(", ")}` : ""].filter(Boolean).join(" · ") })
      : null,
    s.last_error ? el("div", { class: "fail small", text: s.last_error }) : null,
    report);
}
function renderMcp(r) {
  $("mcp-list").replaceChildren(...(r.servers.length ? r.servers.map(serverRow) : [el("p", { class: "muted", text: "No servers yet." })]));
  $("mcp-file").textContent = `Saved in ${r.file}`;
}
async function loadMcp() {
  try { renderMcp(await api("/api/mcp/servers")); } catch (e) { $("mcp-msg").textContent = e.message; }
  try {
    const presets = await api("/api/mcp/presets");
    $("presets").replaceChildren(...presets.map((p) => el("button", { class: "chip", text: `+ ${p.name}`, onclick: () => presetForm(p) })));
  } catch { /* none */ }
}
function presetForm(p) {
  const f = $("preset-form");
  const inputs = {};
  f.replaceChildren(el("h3", { text: `Add ${p.name}` }), el("p", { class: "muted small", text: p.about }));
  for (const fl of p.fields) {
    const i = el("input", { type: fl.secret ? "password" : "text", autocomplete: "off", value: fl.default || "" });
    inputs[fl.key] = i;
    f.append(el("label", { class: "field" }, fl.label, i));
  }
  const msg = el("p", { class: "small" });
  f.append(el("div", { class: "row" },
    el("button", { class: "primary", type: "submit", text: `Add ${p.name}` }),
    el("button", { type: "button", text: "Cancel", onclick: () => f.classList.add("hidden") })), msg);
  f.onsubmit = async (e) => {
    e.preventDefault();
    const values = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value]));
    try {
      renderMcp(await api(`/api/mcp/presets/${p.id}`, { method: "POST", body: { values } }));
      f.classList.add("hidden");
      $("mcp-msg").textContent = `${p.name} added. Press Probe to try it.`;
    } catch (err) { msg.textContent = err.message; msg.className = "small error"; }
  };
  f.classList.remove("hidden");
}
$("mcp-import").addEventListener("click", async () => {
  try {
    const r = await api("/api/mcp/import", { method: "POST", body: { text: $("mcp-paste").value } });
    renderMcp(r);
    $("mcp-paste").value = "";
    $("mcp-msg").textContent = `Added: ${r.added.join(", ")}`;
    $("mcp-msg").className = "small ok";
  } catch (e) {
    $("mcp-msg").textContent = e.message;
    $("mcp-msg").className = "small error";
  }
});

// ------------------------------------------------------------------ settings
function settingsMsg(text, bad) { $("s-msg").textContent = text; $("s-msg").className = bad ? "small error" : "small ok"; }
async function saveSettings(body, note) {
  try {
    await api("/api/settings", { method: "POST", body });
    await refreshStatus();
    loadSettings();
    settingsMsg(note || "Saved.");
  } catch (e) { settingsMsg(e.message, true); }
}
function loadSettings() {
  if (!settings) return;
  $("s-name").value = settings.assistant_name;
  $("s-callme").value = settings.call_me;
  $("s-styles").replaceChildren(...settings.talk_styles.map((st) => el("button", {
    class: settings.talk_style === st.id ? "on" : "", role: "radio", "aria-checked": String(settings.talk_style === st.id),
    text: st.label, onclick: () => saveSettings({ talk_style: st.id }, `${st.label}.`) })));
  const cur = settings.talk_styles.find((s) => s.id === settings.talk_style);
  $("s-style-about").textContent = (cur ? cur.about + " " : "") + "Warnings and anything that cannot be undone always stay in full sentences.";
  $("s-active").textContent = settings.active_provider
    ? `Thinking with ${settings.providers.find((p) => p.id === settings.active_provider).label}: ${settings.active_model}`
    : "No AI key yet.";
  $("s-keys").replaceChildren(...settings.providers.map((p) => el("tr", {},
    el("td", { text: p.label }), el("td", { class: p.has_key ? "ok" : "muted", text: p.has_key ? "key saved" : "no key" }),
    el("td", {}, p.has_key
      ? el("button", { class: "danger", text: "Remove", onclick: async () => {
          await api("/api/keys", { method: "POST", body: { provider: p.id, key: "" } });
          await refreshStatus(); loadSettings();
        } })
      : el("a", { href: p.key_url, target: "_blank", rel: "noopener noreferrer", text: "Get a key" })))));
  fillProviders($("s-key-provider"), false);
  fillProviders($("s-provider"), true);
  $("s-provider").value = settings.provider || "";
  $("s-model").value = settings.model || "";
  $("s-folder").textContent = `Settings, MCP servers and the activity log are in ${settings.data_dir}`;
  $("speak").checked = !!settings.voice_replies;
  loadMemory();
}
async function loadMemory() {
  try {
    const m = await api("/api/memory");
    $("s-memory").replaceChildren(...(m.items.length ? m.items.map((i) => el("tr", {},
      el("td", { text: i.fact }),
      el("td", {}, el("button", { class: "danger", text: "Forget", onclick: async () => {
        await api(`/api/memory/${encodeURIComponent(i.id)}`, { method: "DELETE" }); loadMemory();
      } })))) : [el("tr", {}, el("td", { class: "muted", text: "Nothing yet. Say \"remember that…\" in a chat." }))]));
    $("s-workspace").textContent = `Atlas's folder for files: ${m.workspace}. It reads files there freely and asks before writing.`;
  } catch { /* offline */ }
}
$("s-names-save").addEventListener("click", () => saveSettings({ assistant_name: $("s-name").value.trim() || "Atlas", call_me: $("s-callme").value.trim() }));
$("s-jarvis").addEventListener("click", () => saveSettings({ assistant_name: "JARVIS", call_me: "sir" }, "JARVIS it is, sir."));
$("s-brain-save").addEventListener("click", () => saveSettings({ provider: $("s-provider").value, model: $("s-model").value.trim() }));
$("s-key-save").addEventListener("click", async () => {
  try {
    await api("/api/keys", { method: "POST", body: { provider: $("s-key-provider").value, key: $("s-key").value.trim() } });
    $("s-key").value = "";
    await refreshStatus(); loadSettings();
    settingsMsg("Key saved.");
  } catch (e) { settingsMsg(e.message, true); }
});

// ------------------------------------------------------------------ activity
async function loadActivity() {
  try {
    const rows = await api("/api/activity");
    $("activity").replaceChildren(...rows.map((r) => el("tr", {},
      el("td", { class: "muted", text: new Date(r.at * 1000).toLocaleString() }),
      el("td", { text: r.action }),
      el("td", { class: "muted", text: JSON.stringify(r.detail) }))));
  } catch { /* offline */ }
}

// ------------------------------------------------------------------ turn off
$("turn-off").addEventListener("click", async () => {
  if (!confirm("Turn Atlas off?")) return;
  try { await api("/api/quit", { method: "POST" }); } catch { /* already stopping */ }
  document.body.replaceChildren(el("main", {}, el("h2", { text: "Atlas is off" }),
    el("p", { class: "muted", text: "You can close this window. Start Atlas again from its desktop icon." })));
});

// ------------------------------------------------------------------ start
refreshStatus().then(() => { loadTranscript(); if (settings) $("speak").checked = !!settings.voice_replies; });
setInterval(pollApprovals, 1000);
setInterval(refreshStatus, 15000);
