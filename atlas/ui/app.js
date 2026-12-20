// Atlas window. All text from the AI, MCP servers, files and settings is inserted with textContent, never as HTML.
"use strict";

const $ = (id) => document.getElementById(id);

let atlasOff = false;  // after Turn off, nothing more is asked of the server
async function api(path, opts = {}) {
  if (atlasOff && path !== "/api/quit") throw new Error("Atlas is off.");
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
  for (const c of children) if (c !== null && c !== undefined && c !== false) e.append(c);
  return e;
}

const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } },
};

function toast(text) {
  const t = el("div", { class: "toast", role: "status", text });
  $("toasts").append(t);
  setTimeout(() => t.remove(), 12000);
}

// ------------------------------------------------------------------ navigation
let page = "home";
function show(p) {
  page = p;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.page === p));
  document.querySelectorAll(".page").forEach((s) => s.classList.toggle("hidden", s.id !== `page-${p}`));
  const shown = $(`page-${p}`), had = document.activeElement;
  if (shown && had && had !== document.body && had.closest(".page.hidden")) {  // focus was on a page now hidden
    shown.setAttribute("tabindex", "-1");
    shown.focus({ preventScroll: true });
  }
  ({ home: loadHome, mcp: loadMcp, settings: loadSettings, activity: loadActivity, approvals: pollApprovals,
     memory: () => { loadMemory(); loadKnowledge(); }, missions: loadMissions,
     capabilities: () => { loadCapabilities(); loadSelftest(false); }, write: loadWriting, voices: loadVoices })[p]?.();
}
document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => show(t.dataset.page)));
document.querySelectorAll("[data-goto]").forEach((b) => b.addEventListener("click", () => show(b.dataset.goto)));

// ------------------------------------------------------------------ status
let settings = null;
async function refreshStatus() {
  try {
    settings = await api("/api/settings");
    $("brand-name").textContent = settings.assistant_name;
    document.title = settings.assistant_name;
    $("brand-status").textContent = settings.active_provider ? "Online" : "Needs an AI key";
    $("guest-tag").classList.toggle("hidden", !settings.guest);
    $("status-dot").className = "dot " + (settings.active_provider ? "on" : "bad");
    const p = settings.providers.find((x) => x.id === settings.active_provider);
    $("status-brain").textContent = p ? (settings.provider ? `Brain: ${p.label}` : "Brain: automatic") : "";
    $("setup").classList.toggle("hidden", !!settings.active_provider);
    $("model-note").textContent = settings.active_provider ? (settings.provider ? `Thinking with ${settings.active_model}` : "Brain chosen per message") : "";
    fillProviders($("setup-provider"), false);
    updateSetupLink();
  } catch {
    $("brand-status").textContent = "Offline";
    $("status-dot").className = "dot bad";
  }
}

function fillProviders(select, withAuto) {
  const keep = select.value;
  select.replaceChildren();
  if (withAuto) select.append(el("option", { value: "", text: "Automatic (best brain per message)" }));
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
    if (settings && settings.active_provider && store.get("atlas.toured", "") !== "1") startTour();
  } catch (e) {
    $("setup-error").textContent = e.message;
    $("setup-error").classList.remove("hidden");
  }
});

// ------------------------------------------------------------------ home
function greetingWord() {
  const h = new Date().getHours();
  return h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}
function bar(label, value, text) {
  return el("div", { class: "bar" },
    el("div", { class: "label" }, el("span", { text: label }), el("span", { class: "muted", text })),
    el("div", { class: "track" }, el("div", { class: "fill" + (value >= 85 ? " hot" : ""), style: null })));
}
// While you were away: what happened since you last pressed "Got it" (from Atlas's own activity log)
async function loadAway() {
  const since = Number(store.get("atlas.seen", "0")) || 0;
  let items = [];
  try { items = await api(`/api/away?since=${since}`); } catch { return; }
  $("away").classList.toggle("hidden", items.length === 0);
  const icon = { mission: "◎", alert: "🛡", reminder: "⏰", stop: "■" };
  $("away-list").replaceChildren(...items.map((x) => el("li", { text: `${icon[x.kind] || "•"} ${new Date(x.at * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}: ${x.text}` })));
}
$("away-ok").addEventListener("click", () => { store.set("atlas.seen", String(Date.now() / 1000)); $("away").classList.add("hidden"); });

async function loadSuggestions() {
  let r;
  try { r = await api("/api/suggestions"); } catch { return; }
  $("suggest").classList.toggle("hidden", r.items.length === 0);
  $("suggest-list").replaceChildren(...r.items.map((x) => el("li", {},
    el("span", { text: x.text + " " }),
    x.kind === "trust"
      ? el("button", { class: "link", text: "Stop asking", onclick: async () => { await api("/api/trust", { method: "POST", body: { tool: x.tool, trusted: true } }); loadSuggestions(); } })
      : el("button", { class: "link", text: "Ask Atlas", onclick: () => { show("chat"); send(x.ask); } }))));
  const day = new Date().toDateString();
  if (r.level === "eager" && r.items.length && store.get("atlas.suggested", "") !== day) {
    store.set("atlas.suggested", day);
    toast("Suggestions for today: " + r.items.map((x) => x.text).join(" "));
  }
}

async function loadToday() {
  try {
    const t = await api("/api/today");
    const bits = [];
    if (t.files.length) bits.push(t.files.length + " file(s) changed: " + t.files.slice(0, 5).join(", ") + (t.files.length > 5 ? "…" : ""));
    if (t.missions_finished || t.missions_started) bits.push(t.missions_finished + " of " + t.missions_started + " mission(s) finished");
    if (t.memories) bits.push(t.memories + " thing(s) remembered");
    if (t.reminders) bits.push(t.reminders + " reminder(s)");
    if (t.alerts) bits.push(t.alerts + " alert(s)");
    if (t.asked) bits.push(t.asked + " permission(s) answered");
    $("today").classList.toggle("hidden", !bits.length);
    $("today-text").textContent = bits.join(" · ");
  } catch { /* offline */ }
}
async function loadStartList() {
  if (store.get("atlas.start.hidden", "") === "1") { $("start-list").classList.add("hidden"); return; }
  let mem = [], conv = [];
  try { mem = (await api("/api/memory")).items; conv = (await api("/api/chat")).messages; } catch { return; }
  const items = [
    ["Add an AI brain (Groq is free; Local AI works offline)", !!(settings && settings.active_provider), "settings"],
    ["Take the quick tour", store.get("atlas.toured", "") === "1", "tour"],
    ["Ask Atlas something", conv.some((m) => m.role === "user"), "chat"],
    ["Tell Atlas something to remember", mem.length > 0, "chat"],
  ];
  $("start-list").classList.toggle("hidden", items.every((x) => x[1]));  // gone once everything is done
  $("start-items").replaceChildren(...items.map(([text, done, go]) => el("li", {},
    el("span", { text: (done ? "✓ " : "○ ") + text, class: done ? "muted" : "" }),
    done ? null : el("button", { class: "link", text: " Do it", onclick: () => (go === "tour" ? startTour() : show(go)) }))));
}
$("start-hide").addEventListener("click", () => { store.set("atlas.start.hidden", "1"); $("start-list").classList.add("hidden"); });

async function loadHome() {
  loadAway();
  loadSuggestions();
  loadToday();
  loadStartList();
  $("greeting").textContent = greetingWord();
  $("greet-name").textContent = settings && settings.call_me ? `, ${settings.call_me}.` : ".";
  try {
    const s = await api("/api/system");
    const bars = [bar("Processor", s.cpu_percent, `${s.cpu_percent}%`), bar("Memory", s.memory_percent, `${s.memory_percent}%`),
      bar("Disk", s.disk_percent, `${s.disk_free} free`)];
    const widths = [s.cpu_percent, s.memory_percent, s.disk_percent];
    $("sys-bars").replaceChildren(...bars);
    bars.forEach((b, i) => { b.querySelector(".fill").style.width = `${Math.min(100, widths[i])}%`; });
  } catch { /* offline */ }
  if (settings) {
    $("home-brains").replaceChildren(...settings.providers.map((p) => el("tr", {},
      el("td", { text: p.label }),
      el("td", { class: "small" }, el("span", { class: "pill" + (p.has_key ? " ready" : ""), text: p.has_key ? "Ready" : "No key" })))));
  }
  try {
    const ms = await api("/api/missions");
    const cur = ms.find((m) => ["running", "planning", "verifying"].includes(m.status)) || ms[0];
    if (!cur) {
      $("home-mission").replaceChildren(el("p", { class: "muted", text: "No mission yet." }),
        el("button", { class: "primary", text: "+ New mission", onclick: () => show("missions") }));
    } else {
      const pct = cur.total ? Math.round((cur.done / cur.total) * 100) : 0;
      const prog = el("div", { class: "progress" }, el("div"));
      prog.firstChild.style.width = `${pct}%`;
      $("home-mission").replaceChildren(el("div", { text: cur.objective }),
        el("div", { class: "muted", text: `${cur.status} · ${cur.done} of ${cur.total} steps` }), prog);
    }
    const busy = await api("/api/agents");  // who is doing what, each with its own Stop
    if (busy.length) {
      $("home-mission").append(el("h4", { class: "small", text: "Working now" }), el("ul", { class: "plain small agents" },
        ...busy.map((a) => el("li", {},
          el("strong", { text: `${a.role}` }), ` (${a.brain || "no brain"}): ${a.step} — ${a.objective.slice(0, 60)}`,
          a.budget ? el("span", { class: "muted", text: ` · ${a.left.toLocaleString()} of ${a.budget.toLocaleString()} tokens left` }) : null,
          " ", el("button", { class: "danger small-btn", text: "Stop", "aria-label": `Stop: ${a.objective.slice(0, 60)}`,
            onclick: async () => { await api(`/api/missions/${a.id}/stop`, { method: "POST" }); loadHome(); } })))));
    }
  } catch { /* offline */ }
  try {
    const rs = await api("/api/reminders");
    $("home-reminders").replaceChildren(...(rs.length ? rs.slice(0, 5).map((r) => el("li", { text: `${r.when} · ${r.text}` }))
      : [el("li", { class: "muted", text: "No reminders." })]));
  } catch { /* offline */ }
  try {
    const rows = await api("/api/activity");
    $("home-activity").replaceChildren(...(rows.length ? rows.slice(0, 6).map((r) => el("li", {},
      el("span", { class: "muted", text: new Date(r.at * 1000).toLocaleTimeString() + "  " }), r.action))
      : [el("li", { class: "muted", text: "Nothing yet." })]));
  } catch { /* offline */ }
}
$("home-diagnose").addEventListener("click", async () => {
  $("sys-diag").replaceChildren(el("li", { class: "muted", text: "Checking…" }));
  try {
    const found = await api("/api/system/diagnose");
    $("sys-diag").replaceChildren(...found.map((f) => el("li", {},
      el("span", { class: f.level === "ok" ? "ok" : f.level === "warning" ? "warn" : "fail", text: f.level === "ok" ? "✓ " : "! " }),
      `${f.check}: ${f.found}${f.fix ? " — " + f.fix : ""}`)));
  } catch (e) { $("sys-diag").replaceChildren(el("li", { class: "fail", text: e.message })); }
});
$("home-ask").addEventListener("submit", (e) => {
  e.preventDefault();
  const t = $("home-input").value.trim();
  if (!t) return;
  $("home-input").value = "";
  show("chat");
  send(t);
});
document.querySelectorAll("[data-quick]").forEach((b) => b.addEventListener("click", () => {
  $("home-input").value = b.dataset.quick; $("home-input").focus();
}));
document.querySelectorAll("[data-quick-send]").forEach((b) => b.addEventListener("click", () => { show("chat"); send(b.dataset.quickSend); }));
document.querySelectorAll("[data-handsfree]").forEach((b) => b.addEventListener("click", () => {
  show("chat"); $("handsfree").checked = true; $("speak").checked = true; listen();
}));
$("home-mic").addEventListener("click", () => { show("chat"); listen(); });

// ------------------------------------------------------------------ chat
function brainLine(b) {
  if (!b) return "";
  if (b.council) return `${b.debate ? "Debate" : "Council"}: ${b.council.map((m) => m.label + (m.ok ? "" : " (no answer)")).join(", ")} · judged by ${b.judge}`;
  return `${b.label} · ${b.model}${b.checked === "ok" ? " · double-checked ✓" : b.checked === "corrected" ? " · corrected by the double-check" : ""}`;
}
// ------------------------------------------------------------------ formatted answers, built safely
// Headings, lists, bold, code, tables and links in an AI answer, made with createElement and textContent only:
// nothing from the answer is ever read as HTML, and only http(s) links are made clickable.
function inline(text) {
  const frag = document.createDocumentFragment();
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\((https?:\/\/[^\s)]+)\)|https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"])/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) frag.append(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("**")) frag.append(el("strong", { text: t.slice(2, -2) }));
    else if (t.startsWith("`")) frag.append(el("code", { text: t.slice(1, -1) }));
    else if (t.startsWith("[")) frag.append(el("a", { href: m[2], target: "_blank", rel: "noopener noreferrer", text: t.slice(1, t.indexOf("](")) }));
    else frag.append(el("a", { href: t, target: "_blank", rel: "noopener noreferrer", text: t }));
    last = m.index + t.length;
  }
  if (last < text.length) frag.append(text.slice(last));
  return frag;
}
function formatted(text) {
  const out = document.createDocumentFragment();
  const lines = String(text).split("\n");
  let para = [];
  const flush = () => {
    if (!para.length) return;
    const p = el("p");
    para.forEach((l, i) => { if (i) p.append(el("br")); p.append(inline(l)); });
    out.append(p);
    para = [];
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {  // a code block, kept exactly
      flush();
      const code = [];
      for (i++; i < lines.length && !lines[i].trim().startsWith("```"); i++) code.push(lines[i]);
      out.append(el("pre", {}, el("code", { text: code.join("\n") })));
      continue;
    }
    const h = line.match(/^(#{1,3})\s+(.*)$/);
    if (h) { flush(); out.append(el(`h${h[1].length + 2}`, {}, inline(h[2]))); continue; }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {  // a list, bulleted or numbered
      flush();
      const ordered = /^\s*\d/.test(line);
      const list = el(ordered ? "ol" : "ul");
      const same = ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*•]\s+/;  // a change from bullets to numbers starts a new list
      for (; i < lines.length && same.test(lines[i]); i++) {
        list.append(el("li", {}, inline(lines[i].replace(/^\s*([-*•]|\d+[.)])\s+/, ""))));
      }
      i--;
      out.append(list);
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1] || "")) {  // a table
      flush();
      const cells = (l) => l.trim().slice(1, -1).split("|").map((c) => c.trim());
      const table = el("table", {}, el("thead", {}, el("tr", {}, ...cells(line).map((c) => el("th", {}, inline(c))))));
      const body = el("tbody");
      for (i += 2; i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i]); i++) {
        body.append(el("tr", {}, ...cells(lines[i]).map((c) => el("td", {}, inline(c)))));
      }
      i--;
      table.append(body);
      out.append(table);
      continue;
    }
    if (!line.trim()) { flush(); continue; }
    para.push(line);
  }
  flush();
  return out;
}

function addMessage(role, text, tools, brain) {
  const m = role === "assistant" ? el("div", { class: "msg assistant formatted" }, formatted(text))
    : el("div", { class: `msg ${role}`, text });
  const meta = [];
  if (tools && tools.length) meta.push("Used: " + tools.map((t) => `${t.tool}${t.ok ? "" : " (failed or not allowed)"}`).join(", "));
  if (brain) meta.push(brainLine(brain));
  if (meta.length) m.append(el("div", { class: "meta", text: meta.join("  ·  ") }));
  if (role === "assistant" && brain) {  // thumbs up or down, kept on this computer
    const rate = (good) => async () => {
      let q = m.previousElementSibling;  // the question this answer was for
      while (q && !q.classList.contains("user")) q = q.previousElementSibling;
      const asked = q ? q.textContent : "";
      try { await api("/api/feedback", { method: "POST", body: { good, answer: String(text).slice(0, 2000), question: asked.slice(0, 2000) } }); }
      catch { return; }
      m.querySelector(".rate").replaceChildren(el("span", { class: "muted small", text: good ? "Thanks." : "Noted: Atlas will count this." }));
    };
    m.append(el("div", { class: "rate" },
      el("button", { class: "icon small-btn", title: "Good answer", "aria-label": "Good answer", text: "👍", onclick: rate(true) }),
      el("button", { class: "icon small-btn", title: "Bad answer", "aria-label": "Bad answer", text: "👎", onclick: rate(false) })));
  }
  $("messages").append(m);
  $("messages").scrollTop = $("messages").scrollHeight;
  return m;
}
// ------------------------------------------------------------------ camera: one picture, only when you press the button
async function snapshot() {
  const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
  try {
    const v = document.createElement("video");
    v.muted = true; v.playsInline = true; v.srcObject = stream;
    await v.play();
    await new Promise((r) => setTimeout(r, 500));  // let the camera settle its exposure
    const c = document.createElement("canvas");
    c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext("2d").drawImage(v, 0, 0);
    return c.toDataURL("image/jpeg", 0.9);
  } finally {
    stream.getTracks().forEach((t) => t.stop());  // the camera goes off as soon as the picture is taken
  }
}
$("camera").addEventListener("click", async () => {
  if (busy) return;
  if (!confirm("Take one picture with your camera? Atlas sends it to your AI brain to look at, turns the camera off " +
               "straight away, and keeps a copy you can erase in Settings. It never turns the camera on by itself.")) return;
  const question = $("input").value.trim() || "What do you see?";
  busy = true; $("send").disabled = true;
  let picture;
  try { picture = await snapshot(); }
  catch (e) { addMessage("error", `The camera could not be used: ${e.message}`); busy = false; $("send").disabled = false; return; }
  const m = addMessage("user", `📷 ${question}`);
  m.append(el("img", { class: "snap", src: picture, alt: "The picture you took" }));
  $("input").value = "";
  const wait = addMessage("assistant thinking", "Looking…");
  try {
    const r = await api("/api/camera/look", { method: "POST", body: { image: picture, question } });
    wait.remove();
    addMessage("assistant", r.answer, [{ tool: "camera", ok: true }]);
    speak(r.answer);
  } catch (e) { wait.remove(); addMessage("error", e.message); }
  busy = false; $("send").disabled = false;
});
async function loadTranscript() {
  try {
    const t = await api("/api/chat");
    $("messages").replaceChildren();
    for (const m of t.messages) addMessage(m.role, m.text, m.tools, m.brain);
  } catch { /* offline */ }
}
let busy = false;
// The orb: listening, thinking, speaking or ready
const ORB = { idle: "Ready", listening: "Listening…", thinking: "Thinking…", speaking: "Speaking…" };
// Barge-in: while Atlas speaks in hands-free mode, talking over it (300 ms of your voice) stops the speech and
// listens. Echo cancellation keeps Atlas from hearing itself; nothing is recorded, only how loud the room is.
const barge = { stream: null, ctx: null, timer: null };
function bargeDetector(ms = 300, ratio = 3, floor = 0.02) {
  let base = null, loudSince = null;
  return (level, now) => {
    if (base === null) { base = Math.max(level, 0.001); return false; }
    if (level > Math.max(floor, base * ratio)) { if (loudSince === null) loudSince = now; return now - loudSince >= ms; }
    loudSince = null;
    base = base * 0.9 + level * 0.1;  // the room's own level, slowly
    return false;
  };
}
async function startBargeIn() {
  if (!$("handsfree").checked || store.get(VOICE_OK, "") !== "1" || !navigator.mediaDevices || barge.timer) return;
  try {
    if (!barge.stream) barge.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch { return; }
  if (!barge.ctx) barge.ctx = new AudioContext();
  if (barge.ctx.state === "suspended") { try { await barge.ctx.resume(); } catch { /* still try */ } }
  const an = barge.ctx.createAnalyser();
  an.fftSize = 1024;
  barge.ctx.createMediaStreamSource(barge.stream).connect(an);
  const buf = new Float32Array(an.fftSize), hit = bargeDetector();
  barge.timer = setInterval(() => {
    an.getFloatTimeDomainData(buf);
    let sum = 0;
    for (const x of buf) sum += x * x;
    if (hit(Math.sqrt(sum / buf.length), performance.now())) {
      stopBargeIn();
      window.__bargedIn = (window.__bargedIn || 0) + 1;
      stopSpeaking();
      setOrb("idle");
      listen();
    }
  }, 30);
}
function stopBargeIn() { clearInterval(barge.timer); barge.timer = null; }
function releaseMic() {
  stopBargeIn();
  if (barge.stream) { barge.stream.getTracks().forEach((t) => t.stop()); barge.stream = null; }
}
function setOrb(state) {
  if (state === "speaking") startBargeIn(); else stopBargeIn();
  $("orb").className = "orb " + state;
  $("orb").title = "Atlas: " + ORB[state];
  $("orb-label").textContent = ORB[state];
}
let spokenRequest = false;  // the next message came from the microphone
async function send(text) {
  if (!text.trim() || busy) return;
  busy = true;
  setOrb("thinking");
  if (spokenRequest && store.get("atlas.ack", "") === "1" && "speechSynthesis" in window) {
    window.speechSynthesis.speak(new SpeechSynthesisUtterance("On it."));  // the small acknowledgement
  }
  spokenRequest = false;
  $("send").disabled = true;
  stopSpeaking();
  addMessage("user", text);
  const many = $("council").checked || $("debate").checked;
  const wait = addMessage("assistant thinking", $("debate").checked ? "The brains are debating…" : many ? "The council is thinking…" : "Thinking…");
  const live = $("speak").checked ? liveSpeaker() : null;
  try {
    let streamed = "";
    const r = await chatStream({ text, council: $("council").checked, debate: $("debate").checked }, (ev) => {
      if (ev.type === "start" && ev.brain && !many) wait.textContent = `Thinking (${ev.brain})…`;
      else if (ev.type === "tool") wait.textContent = `Using ${ev.tool.replace(/_/g, " ")}…`;
      else if (ev.type === "delta") {
        streamed += ev.text;
        wait.className = "msg assistant streaming"; wait.textContent = streamed;
        $("messages").scrollTop = $("messages").scrollHeight;
        live?.feed(streamed);
      }
    });
    wait.remove();
    addMessage("assistant", r.answer, r.tools, r.brain);
    if (r.instant === "page" && r.page) show(r.page);
    if (r.instant === "stop") pollStopped();
    if (r.next && r.next.length) {  // a guess at the next step: a button, never done by itself
      $("messages").append(el("div", { class: "chips next-steps" }, ...r.next.map((t) =>
        el("button", { class: "chip", text: t, onclick: (e) => { e.target.parentElement.remove(); send(t); } }))));
    }
    const next = () => { if ($("handsfree").checked) listen(); };
    if (live) live.finish(r.answer, next);
    else if ($("speak").checked) speak(r.answer, next);
    else next();
  } catch (e) {
    wait.remove();
    addMessage("error", e.message);
  } finally {
    busy = false;
    $("send").disabled = false;
    $("pending-inline").replaceChildren();
    if ($("orb").classList.contains("thinking")) setOrb("idle");
  }
}
$("handsfree").addEventListener("change", () => { if (!$("handsfree").checked) releaseMic(); });  // the microphone is let go
$("composer").addEventListener("submit", (e) => { e.preventDefault(); const t = $("input").value; $("input").value = ""; send(t); });
$("input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); } });
$("new-chat").addEventListener("click", async () => { await api("/api/chat/reset", { method: "POST" }); $("messages").replaceChildren(); });

// ------------------------------------------------------------------ voice (the browser's own speech support)
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
const VOICE_OK = "atlas.voice.consent";
if (!Recognition) { $("mic").disabled = true; $("mic").title = "Speech input is not available in this browser"; }
const PAUSE_MS = 1600;  // how long a silence ends what you are saying
const YES = /^(yes|yeah|yep|allow( it)?|go ahead|ok(ay)?|sure|do it)[.!]?$/i, NO = /^(no|nope|don'?t|do not|stop|cancel|deny)( it)?[.!]?$/i;
// Spoken approvals: "yes" allows a waiting lookup that only reads public information; "no" refuses any waiting request
// (saying no is always safe). Anything that changes, sends or controls something is still allowed only by a click.
// Approve by voice with a code (idea A56, off by default): a change is allowed by voice only when you say "allow"
// and the code shown with the request, so only someone who can see this screen can say it (not a TV or a person
// across the room). It is not voice biometrics: it does not know whose voice it is.
const CODE_WORDS = ["amber", "river", "cedar", "orbit", "maple", "coral", "delta", "ember", "lotus", "pearl", "harbor", "willow"];
const NUMBER_WORDS = { two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9 };
const voiceCodes = {};
function voiceCodeFor(a) {
  if (!voiceCodes[a.id]) {
    const r = new Uint32Array(2); crypto.getRandomValues(r);
    voiceCodes[a.id] = `${CODE_WORDS[r[0] % CODE_WORDS.length]} ${2 + (r[1] % 8)}`;
  }
  return voiceCodes[a.id];
}
function saidCode(said, code) {
  const words = said.toLowerCase().replace(/[^a-z0-9 ]/g, " ").split(/\s+/).map((w) => String(NUMBER_WORDS[w] || w));
  const [word, num] = code.split(" ");
  return words.includes("allow") && words.includes(word) && words.includes(num);
}
function answerByVoice(said) {
  if (pendingList.length !== 1) return false;
  const a = pendingList[0], t = said.trim();
  const decide = (allow) => api("/api/approvals/" + a.id, { method: "POST", body: { allow } }).then(pollApprovals).catch(() => {});
  if (NO.test(t)) { decide(false); toast("Not allowed: " + a.explain); return true; }
  if ($("voice-code").checked && /\ballow\b/i.test(t)) {
    if (saidCode(t, voiceCodeFor(a))) { decide(true); toast("Allowed by voice with the code: " + a.explain); return true; }
    toast(`That was not the code. To allow, say: allow ${voiceCodeFor(a)}`);
    return true;
  }
  if (YES.test(t)) {
    if (a.trustable) { decide(true); toast("Allowed: " + a.explain); return true; }
    toast($("voice-code").checked ? `To allow this by voice, say: allow ${voiceCodeFor(a)}` : "Saying yes works only for lookups. Please click Allow for: " + a.explain);
    return true;
  }
  return false;
}

// "Hey Atlas" (idea 12, off by default): while the window is open, listen for the wake words, then take the request.
let wakeRec = null;
function wakeWords() {
  const name = ((settings && settings.assistant_name) || "Atlas").toLowerCase();
  return [`hey ${name}`, "hey atlas", `ok ${name}`];
}
function wakeStart() {
  if (!Recognition || !$("wake").checked || wakeRec || rec) return;
  if (store.get(VOICE_OK, "") !== "1") { $("wake").checked = false; toast("Turn on speech input first: press 🎤 once."); return; }
  const w = new Recognition();
  w.continuous = true; w.interimResults = true;
  w.lang = navigator.language || "en-US";
  w.onresult = (e) => {
    const heard = Array.from(e.results).map((r) => r[0].transcript).join(" ").toLowerCase();
    if (wakeWords().some((ww) => heard.includes(ww))) { wakeStop(); if (page !== "chat") show("chat"); listen(); }
  };
  w.onend = () => { if (wakeRec === w) { wakeRec = null; setTimeout(wakeStart, 500); } };  // keep listening while on
  w.onerror = () => {};
  wakeRec = w;
  try { w.start(); $("wake-on").classList.remove("hidden"); } catch { wakeRec = null; }
}
function wakeStop() {
  const w = wakeRec; wakeRec = null;
  if (w) try { w.stop(); } catch { /* already stopped */ }
  $("wake-on").classList.add("hidden");
}
$("wake").addEventListener("change", () => { store.set("atlas.wake", $("wake").checked ? "1" : ""); if ($("wake").checked) wakeStart(); else wakeStop(); });
$("voice-code").addEventListener("change", () => store.set("atlas.voicecode", $("voice-code").checked ? "1" : ""));
$("wake").checked = store.get("atlas.wake", "") === "1";
$("voice-code").checked = store.get("atlas.voicecode", "") === "1";
setTimeout(wakeStart, 3000);
function listen() {
  if (!Recognition) return;
  if (rec) { rec.stop(); return; }
  if (store.get(VOICE_OK, "") !== "1") {
    if (!confirm("Speech input uses your browser's speech recognition. In Edge and Chrome, what you say is sent to " +
                 "Microsoft's or Google's online speech service to be turned into text. Atlas itself does not keep " +
                 "recordings.\n\nTurn on speech input?")) return;
    store.set(VOICE_OK, "1");
  }
  stopSpeaking();  // speaking to Atlas interrupts it
  wakeStop();  // one microphone listener at a time
  rec = new Recognition();
  rec.lang = (settings && settings.reply_language && (settings.languages || {})[settings.reply_language]) || navigator.language || "en-US";
  // Hands-free and the mic button wait for a real pause before sending (not the first breath); push to talk sends
  // when you let go.
  rec.continuous = !pushToTalk;
  rec.interimResults = !pushToTalk;
  let heard = "", pause = null;
  const me = rec;
  rec.onresult = (e) => {
    heard = Array.from(e.results).map((r) => r[0].transcript).join(" ").trim();
    clearTimeout(pause);
    if (me.continuous) pause = setTimeout(() => { if (rec === me) me.stop(); }, PAUSE_MS);
  };
  rec.onend = () => {
    clearTimeout(pause);
    rec = null;
    setTimeout(wakeStart, 1500);  // back to listening for "Hey Atlas", if that is on
    $("mic").classList.remove("listening");
    if ($("orb").classList.contains("listening")) setOrb("idle");
    if (heard && !answerByVoice(heard)) { spokenRequest = true; send(heard); }
  };
  rec.onerror = () => { rec = null; $("mic").classList.remove("listening"); setOrb("idle"); };
  $("mic").classList.add("listening");
  setOrb("listening");
  rec.start();
}
$("mic").addEventListener("click", listen);
// Push to talk: hold Ctrl+Space to speak, let go to send
let pushToTalk = false;
document.addEventListener("keydown", (e) => {
  if (e.code === "Space" && e.ctrlKey && !e.repeat && !pushToTalk && Recognition) {
    e.preventDefault();
    pushToTalk = true;
    if (page !== "chat") show("chat");
    if (!rec) listen();
  }
});
document.addEventListener("keyup", (e) => {
  if (pushToTalk && (e.code === "Space" || e.key === "Control")) {
    pushToTalk = false;
    if (rec) rec.stop();  // the words heard so far are sent
  }
});
// Mini mode: a small window with only the conversation, for keeping Atlas at the side of the screen
function setMini(on) {
  document.body.classList.toggle("mini", on);
  store.set("atlas.mini", on ? "1" : "");
  if (on) show("chat");
}
if (store.get("atlas.mini", "") === "1" || new URLSearchParams(location.search).get("mini") === "1") setMini(true);
$("mini-exit").addEventListener("click", () => setMini(false));
function voices() { return "speechSynthesis" in window ? window.speechSynthesis.getVoices() : []; }
function stopSpeaking() { speechRun++; if ("speechSynthesis" in window) window.speechSynthesis.cancel(); }
let speechRun = 0;  // a newer answer (or stop) cancels the rest of an older one
function speechChunks(text) {
  // sentence by sentence, so speaking starts at once and long answers do not stall (some browsers stop long ones)
  const parts = String(text).slice(0, 6000).replace(/[*#`|>_]+/g, " ").split(/(?<=[.!?])\s+|\n+/).map((x) => x.trim()).filter(Boolean);
  const out = [];
  for (const p of parts) {
    if (out.length && (out[out.length - 1] + " " + p).length <= 220) out[out.length - 1] += " " + p;
    else out.push(p.length > 400 ? p.slice(0, 400) : p);
  }
  return out;
}
function speak(text, done) {
  if (!("speechSynthesis" in window)) { done?.(); return; }
  stopSpeaking();
  const run = ++speechRun;
  const chunks = speechChunks(text);
  if (!chunks.length) { done?.(); return; }
  const v = voices().find((x) => x.name === store.get("atlas.voice", ""));
  const rate = Number(store.get("atlas.rate", "1")) || 1;
  chunks.forEach((c, i) => {
    const u = new SpeechSynthesisUtterance(c);
    if (v) u.voice = v;
    u.rate = rate;
    u.onstart = () => { if (run === speechRun) setOrb("speaking"); };
    if (i === chunks.length - 1) u.onend = () => { if (run === speechRun) { setOrb("idle"); done?.(); } };
    u.onerror = () => { if (run === speechRun && i === chunks.length - 1) setOrb("idle"); };
    window.speechSynthesis.speak(u);
  });
}
// Speaking while the answer is still arriving: each sentence is said as soon as it is complete
function liveSpeaker() {
  if (!("speechSynthesis" in window)) return null;
  stopSpeaking();
  const run = ++speechRun;
  const v = voices().find((x) => x.name === store.get("atlas.voice", ""));
  const rate = Number(store.get("atlas.rate", "1")) || 1;
  let said = "", last = null;
  const say = (t) => {
    for (const c of speechChunks(t)) {
      const u = new SpeechSynthesisUtterance(c);
      if (v) u.voice = v;
      u.rate = rate;
      u.onstart = () => { if (run === speechRun) setOrb("speaking"); };
      window.speechSynthesis.speak(u);
      last = u;
    }
  };
  return {
    feed(sofar) {  // the text so far: say the sentences that are now complete
      if (run !== speechRun) return;
      const rest = sofar.slice(said.length);
      const m = rest.match(/^[\s\S]*[.!?](?=\s)/);
      if (m && m[0].trim().length > 1) { said += m[0]; say(m[0]); }
    },
    finish(final, done) {  // the finished answer: say what is left (the checked answer may add a note)
      if (run !== speechRun) { done?.(); return; }
      const rest = final.startsWith(said) ? final.slice(said.length) : said ? "" : final;
      if (rest.trim()) say(rest);
      const end = () => { if (run === speechRun) { setOrb("idle"); done?.(); } };
      if (last && window.speechSynthesis.speaking) last.onend = end; else end();
    },
  };
}
// The answer as it arrives (falls back to waiting for the whole answer if streaming is not there)
async function chatStream(body, onEvent) {
  if (atlasOff) throw new Error("Atlas is off.");
  let r;
  try {
    r = await fetch("/api/chat/stream", { method: "POST", headers: { "x-atlas-client": "1", "content-type": "application/json" },
      body: JSON.stringify(body) });
  } catch { return api("/api/chat", { method: "POST", body }); }
  if (r.status === 404 || r.status === 405 || !r.body) return api("/api/chat", { method: "POST", body });
  if (!r.ok) {
    let d = null; try { d = await r.json(); } catch { /* empty */ }
    throw new Error((d && d.detail) || `Error ${r.status}`);
  }
  const reader = r.body.getReader(), dec = new TextDecoder();
  let buf = "", result = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
      if (!chunk.startsWith("data:")) continue;
      const ev = JSON.parse(chunk.slice(5));
      if (ev.type === "error") throw new Error(ev.detail || "Something went wrong.");
      if (ev.type === "done") result = ev.result;
      else onEvent(ev);
    }
  }
  if (!result) throw new Error("The answer was cut off; try again.");
  return result;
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
      a.trustable ? el("button", { text: "Always allow " + a.trustable, title: "Only reads public information; you can undo this in Settings",
        onclick: async () => { await decide(true); try { await api("/api/trust", { method: "POST", body: { tool: a.tool, trusted: true } }); } catch { /* shown in Settings */ } } }) : null,
      el("button", { class: "danger", text: "Don't allow", onclick: () => decide(false) }),
      el("span", { class: "muted small", text: `Risk: ${a.risk}. Waits up to 5 minutes, then counts as no.` })),
    $("voice-code").checked ? el("div", { class: "small", text: `To allow by voice, say: allow ${voiceCodeFor(a)}` }) : null);
}
let lastPending = "";
// ------------------------------------------------------------------ theme
function applyTheme() { document.documentElement.dataset.theme = store.get("atlas.theme", "dark"); }
applyTheme();
$("s-light").addEventListener("change", () => { store.set("atlas.theme", $("s-light").checked ? "light" : "dark"); applyTheme(); });

// ------------------------------------------------------------------ command palette (Ctrl+K)
const COMMANDS = [
  ["Go to Home", () => show("home")], ["Go to Chat", () => show("chat")], ["Go to Missions", () => show("missions")],
  ["Go to Permissions", () => show("approvals")], ["Go to MCP servers", () => show("mcp")], ["Go to Memory", () => show("memory")],
  ["Go to the writing room", () => show("write")], ["Go to Capabilities", () => show("capabilities")], ["Go to Activity", () => show("activity")], ["Go to Settings", () => show("settings")],
  ["New conversation", () => { show("chat"); $("new-chat")?.click(); }],
  ["Stop everything", () => stopEverything()],
  ["Show the tour again", () => startTour()],
  ["Mini mode (only the conversation)", () => setMini(!document.body.classList.contains("mini"))],
  ["Switch light or dark theme", () => { store.set("atlas.theme", store.get("atlas.theme", "dark") === "light" ? "dark" : "light"); applyTheme(); }],
  ["Read answers aloud on or off", () => { $("speak").checked = !$("speak").checked; $("speak").dispatchEvent(new Event("change")); }],
  ["Back up now", () => { show("settings"); $("backup-now").click(); }],
  ["Guest mode on or off", () => saveSettings({ guest: !(settings && settings.guest) }, settings && settings.guest ? "Guest mode off." : "Guest mode on.")],
  ["Prepare my day", () => askFromPalette("Prepare my day.")],
  ["What's wrong with my computer?", () => askFromPalette("Find out what's wrong with my computer.")],
];
let paletteItems = [], paletteSel = 0;
function askFromPalette(text) { show("chat"); $("input").value = text; $("composer").requestSubmit(); }
function renderPalette() {
  const q = $("palette-input").value.trim().toLowerCase();
  paletteItems = COMMANDS.filter(([name]) => !q || name.toLowerCase().includes(q));
  if (q) paletteItems.push([`Ask Atlas: "${$("palette-input").value.trim()}"`, () => askFromPalette($("palette-input").value.trim())]);
  paletteSel = Math.min(paletteSel, Math.max(paletteItems.length - 1, 0));
  $("palette-list").replaceChildren(...paletteItems.map(([name, run], i) =>
    el("li", { class: i === paletteSel ? "sel" : "", text: name, onclick: () => { closePalette(); run(); } })));
}
function openPalette() { $("palette").classList.remove("hidden"); $("palette-input").value = ""; paletteSel = 0; renderPalette(); $("palette-input").focus(); }
function closePalette() { $("palette").classList.add("hidden"); }
$("palette-input").addEventListener("input", () => { paletteSel = 0; renderPalette(); });
$("palette-input").addEventListener("keydown", (e) => {
  if (e.key === "Escape") closePalette();
  else if (e.key === "ArrowDown") { paletteSel = Math.min(paletteSel + 1, paletteItems.length - 1); renderPalette(); e.preventDefault(); }
  else if (e.key === "ArrowUp") { paletteSel = Math.max(paletteSel - 1, 0); renderPalette(); e.preventDefault(); }
  else if (e.key === "Enter" && paletteItems[paletteSel]) { const run = paletteItems[paletteSel][1]; closePalette(); run(); }
});
$("palette").addEventListener("click", (e) => { if (e.target === $("palette")) closePalette(); });
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) { e.preventDefault(); openPalette(); }
});

// ------------------------------------------------------------------ stop everything (the panic button)
function showStopped(on) {
  $("stopped-banner").classList.toggle("hidden", !on);
  $("stop-all").classList.toggle("hidden", on);
}
async function stopEverything() {
  stopSpeaking();
  try {
    const r = await api("/api/stop-everything", { method: "POST", body: {} });
    toast(`Stopped. ${r.missions_stopped} mission(s) stopped, ${r.approvals_refused} permission request(s) refused.`);
    showStopped(true);
  } catch (e) { toast(e.message); }
}
$("stop-all").addEventListener("click", stopEverything);
$("unlock").addEventListener("click", async () => {
  try { await api("/api/unlock", { method: "POST", body: {} }); showStopped(false); toast("Unlocked: Atlas can act again."); }
  catch (e) { toast(e.message); }
});
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey && e.altKey && (e.key === "x" || e.key === "X")) { e.preventDefault(); stopEverything(); }
});
async function pollStopped() {
  try {
    const h = await api("/api/health");
    showStopped(!!h.stopped);
    $("safe-banner").classList.toggle("hidden", !h.safe_mode);
  } catch { /* offline: leave as is */ }
}

let pendingList = [];
async function pollApprovals() {
  let list = [];
  try { list = await api("/api/approvals"); } catch { return; }
  pendingList = list;
  const sig = list.map((a) => a.id).join(",");
  $("badge").textContent = String(list.length);
  $("badge").classList.toggle("hidden", list.length === 0);
  $("approvals-empty").classList.toggle("hidden", list.length > 0);
  if (sig === lastPending) return;
  lastPending = sig;
  $("approvals-list").replaceChildren(...list.map(approvalCard));
  $("pending-inline").replaceChildren(...list.map(approvalCard));
  if (list.length) {
    if (page !== "chat" && page !== "approvals") toast(`Atlas needs your permission: ${list[0].explain}`);
    if ($("speak").checked) speak("I need your permission for something.");
  }
}

// ------------------------------------------------------------------ reminders
let whileAway = [];
async function pollReminders() {
  try {
    let present = true;  // keyboard and mouse idle time on the computer (no camera); unknown counts as present
    try { present = (await api("/api/presence")).present; } catch { /* older Atlas */ }
    for (const r of await api("/api/reminders/due")) {
      toast(`⏰ Reminder: ${r.text}`);
      if (!present) whileAway.push(`Reminder: ${r.text}`);
      else if ($("speak").checked) speak(`Reminder: ${r.text}`);
    }
    for (const a of await api("/api/alerts")) { toast(`🛡 Guardian: ${a.text}`); if (!present) whileAway.push(a.text); }
    if (present && whileAway.length) {
      const said = `While you were away: ${whileAway.join(". ")}`;
      toast(said);
      if ($("speak").checked) speak(said);
      whileAway = [];
    }
  } catch { /* offline */ }
}

// ------------------------------------------------------------------ missions
let selectedMission = null;
async function loadMissions() {
  try {
    const ms = await api("/api/missions");
    $("mission-list").replaceChildren(el("h3", { text: "All missions" }), ...(ms.length ? ms.map((m) => el("div", {
      class: "mission-item" + (m.id === selectedMission ? " sel" : ""), onclick: () => { selectedMission = m.id; loadMissions(); } },
      el("div", { text: (m.parent ? "↳ " : "") + m.objective }),
      el("div", { class: "muted small" }, el("span", { class: "status", text: m.status }), ` · ${m.done} of ${m.total} steps`
        + (m.children.length ? ` · ${m.children.length} part mission${m.children.length > 1 ? "s" : ""}` : "")
        + (m.parent ? " · part of a bigger mission" : ""))))
      : [el("p", { class: "muted", text: "No missions yet." })]));
    if (selectedMission) await showMission(selectedMission);
  } catch (e) { $("mission-msg").textContent = e.message; }
}
async function showMission(id) {
  const m = await api(`/api/missions/${id}`);
  const icon = { done: "✓", failed: "✗", running: "…", pending: "·", replaced: "↺", skipped: "–" };
  const live = ["running", "planning", "verifying"].includes(m.status);
  $("mission-detail").replaceChildren(
    el("h3", {}, el("span", { text: m.objective }), el("span", { class: "status muted", text: m.status })),
    el("div", { class: "row" },
      live ? el("button", { class: "danger", text: "Stop", onclick: async () => { await api(`/api/missions/${id}/stop`, { method: "POST" }); loadMissions(); } }) : null,
      ["interrupted", "stopped", "failed"].includes(m.status) && !m.parent ? el("button", { text: "Resume", onclick: async () => {
        try { await api(`/api/missions/${id}/resume`, { method: "POST" }); } catch (e) { toast(e.message); } loadMissions(); } }) : null),
    el("ul", { class: "steps" }, ...m.steps.map((s) => el("li", {},
      el("strong", { text: `${icon[s.status] || "?"} ${s.n}. ${s.title}` }),
      s.role ? el("span", { class: "tag tested", text: s.role }) : null,
      s.parallel ? el("span", { class: "tag", text: "at the same time" }) : null,
      s.child ? el("button", { class: "small", text: "Open its mission", onclick: () => { selectedMission = s.child; loadMissions(); } }) : null,
      el("div", { class: "muted small", text: `${s.status}${s.attempts ? `, attempt ${s.attempts}` : ""}${s.result ? " — " + s.result : ""}` }),
      s.tools.length ? el("div", { class: "muted small", text: "Tools: " + s.tools.map((t) => t.tool + (t.ok ? "" : " (failed)")).join(", ") }) : null))),
    m.status === "done" ? el("div", { class: "row" }, el("button", { text: "Save as workflow", onclick: async () => {
      const name = prompt("Name for this workflow:", m.objective.slice(0, 40));
      if (!name) return;
      try { await api(`/api/workflows/from-mission/${id}`, { method: "POST", body: { name } }); toast(`Workflow "${name}" saved (Memory page).`); }
      catch (e) { toast(e.message); } } })) : null,
    m.verdict ? el("p", { class: m.verdict.complete ? "ok" : "warn", text: (m.verdict.complete ? "Verified complete: " : "Not complete: ") + m.verdict.verdict }) : null,
    m.report ? el("div", {}, el("div", { class: "muted small", text: `Report saved as ${m.report_file}` }), el("div", { class: "report", text: m.report })) : null,
    el("details", {}, el("summary", { class: "small muted", text: "Log" }),
      el("ul", { class: "plain small" }, ...m.log.map((l) => el("li", { text: `${new Date(l.at * 1000).toLocaleTimeString()}  ${l.text}` })))));
}
$("mission-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const objective = $("mission-objective").value.trim();
  if (!objective) return;
  try {
    const m = await api("/api/missions", { method: "POST", body: { objective } });
    $("mission-objective").value = "";
    selectedMission = m.id;
    $("mission-msg").textContent = "Mission started. Approve anything sensitive when Atlas asks.";
    loadMissions();
  } catch (err) { $("mission-msg").textContent = err.message; }
});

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
    } catch (e) { report.replaceChildren(el("li", { class: "fail", text: e.message })); }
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
  } catch (e) { $("mcp-msg").textContent = e.message; $("mcp-msg").className = "small error"; }
});

// ------------------------------------------------------------------ memory and reminders
async function loadMemory() {
  try {
    const m = await api("/api/memory");
    const change = async (i, body) => { try { await api("/api/memory/" + encodeURIComponent(i.id), { method: "PATCH", body }); } catch { /* gone */ } loadMemory(); };
    $("s-memory").replaceChildren(...(m.items.length ? m.items.map((i) => el("tr", {},
      el("td", { text: (i.important ? "★ " : "") + i.fact }),
      el("td", { class: "small" },
        (() => {
          const sel = el("select", { title: "Which AI may see this", "aria-label": "Which AI may see this", onchange: (e) => change(i, { privacy: e.target.value }) },
            el("option", { value: "any", text: "Any AI" }), el("option", { value: "local", text: "Local AI only" }),
            el("option", { value: "me", text: "Only me" }));
          sel.value = i.privacy || "any";
          return sel;
        })(),
        el("button", { class: "small-btn", text: i.important ? "Unpin" : "Pin", title: "Pinned facts are always given to the AI",
          onclick: () => change(i, { important: !i.important }) })),
      el("td", {}, el("button", { class: "danger", text: "Forget", onclick: async () => {
        await api(`/api/memory/${encodeURIComponent(i.id)}`, { method: "DELETE" }); loadMemory();
      } })))) : [el("tr", {}, el("td", { class: "muted", text: "Nothing yet. Say \"remember that…\" in a chat." }))]));
    $("s-workspace").textContent = `Atlas's folder for files: ${m.workspace}. It reads files there freely and asks before writing.`;
  } catch { /* offline */ }
  try {
    const rs = await api("/api/reminders");
    $("reminder-list").replaceChildren(...(rs.length ? rs.map((r) => el("tr", {},
      el("td", { class: "muted", text: r.when }), el("td", { text: r.text }),
      el("td", {}, el("button", { text: "Done", onclick: async () => { await api(`/api/reminders/${r.id}/done`, { method: "POST" }); loadMemory(); } }))))
      : [el("tr", {}, el("td", { class: "muted", text: "No reminders." }))]));
  } catch { /* offline */ }
  try {
    const evs = await api("/api/calendar?days=31");
    $("event-list").replaceChildren(...(evs.length ? evs.map((e) => el("tr", {},
      el("td", { class: "muted", text: new Date(e.start).toLocaleString([], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) }),
      el("td", { text: e.title + (e.location ? ` · ${e.location}` : "") }),
      el("td", {}, el("button", { class: "danger", text: "Remove", onclick: async () => {
        await api(`/api/items/calendar/${encodeURIComponent(e.id)}`, { method: "DELETE" }); loadMemory(); } }))))
      : [el("tr", {}, el("td", { class: "muted", text: "Nothing in the next month." }))]));
  } catch { /* offline */ }
  try {
    const ws = await api("/api/watches");
    $("watch-list").replaceChildren(...(ws.length ? ws.map((w) => el("tr", {},
      el("td", { text: w.target }), el("td", { class: "muted", text: `every ${w.every_minutes} min · ${w.changes} change(s)${w.error ? " · " + w.error : ""}` }),
      el("td", {}, el("button", { text: "Stop", onclick: async () => { await api(`/api/watches/${w.id}`, { method: "DELETE" }); loadMemory(); } }))))
      : [el("tr", {}, el("td", { class: "muted", text: "Nothing is being watched." }))]));
  } catch { /* offline */ }
}

function listRows(target, items, cells, kind, empty, extra) {
  $(target).replaceChildren(...(items.length ? items.map((x) => el("tr", {}, ...cells(x).map((c) => el("td", typeof c === "string" ? { text: c } : {}, typeof c === "string" ? null : c)),
    el("td", {}, extra ? extra(x) : null, el("button", { class: "danger", text: "Remove", onclick: async () => {
      if (!confirm("Remove it?")) return;
      await api(`/api/items/${kind}/${encodeURIComponent(x.id)}`, { method: "DELETE" }); loadKnowledge(); } }))))
    : [el("tr", {}, el("td", { class: "muted", text: empty }))]));
}
async function loadKnowledge() {
  try {
    listRows("decision-list", await api("/api/decisions"), (d) => [d.decision + (d.reason ? ` (because ${d.reason})` : ""),
      el("span", { class: "muted", text: (d.project ? d.project + " · " : "") + new Date(d.at * 1000).toLocaleDateString() })], "decisions", "No decisions recorded.");
    listRows("contact-list", await api("/api/contacts"), (c) => [c.name, el("span", { class: "muted", text: [c.phone, c.email, c.note].filter(Boolean).join(" · ") })],
      "contacts", "No contacts yet.");
    try {
      const tr = await api("/api/triggers");
      $("trigger-list").replaceChildren(...(tr.triggers.length ? tr.triggers.map((t) => el("tr", {},
        el("td", { text: "When " + tr.events[t.event] + (t.match ? " (with \"" + t.match + "\")" : "") + ": run \"" + t.workflow + "\"" }),
        el("td", { class: "muted", text: (t.fired || []).length ? "fired " + t.fired.length + "× this hour" : "" }),
        el("td", {}, el("button", { class: "danger", text: "Remove", onclick: async () => { await api("/api/triggers/" + t.id, { method: "DELETE" }); loadKnowledge(); } }))))
        : [el("tr", {}, el("td", { class: "muted", text: "No triggers yet." }))]));
    } catch { /* offline */ }
    listRows("workflow-list", await api("/api/workflows"), (w) => [w.name, el("span", { class: "muted", text: `${w.steps.length} steps · run ${w.runs} time(s)` })],
      "workflows", "No workflows yet.", (w) => el("button", { text: "Run", onclick: async () => {
        const m = await api(`/api/workflows/${w.id}/run`, { method: "POST" }); selectedMission = m.id; show("missions"); } }));
    const g = await api("/api/graph");
    $("link-list").replaceChildren(...(g.links.length ? g.links.slice(0, 30).map((l) => el("tr", {},
      el("td", { text: `${l.a} ↔ ${l.b}` }), el("td", { class: "muted", title: l.because.map((b) => `[${b.source}] ${b.text}`).join("\n"),
        text: `${l.strength} link${l.strength === 1 ? "" : "s"} · ${l.because[0].source}: ${l.because[0].text}` })))
      : [el("tr", {}, el("td", { class: "muted", text: "No links yet. Save contacts and decisions with a project." }))]));
  } catch { /* offline */ }
}
$("vault-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("vault-q").value.trim();
  if (!q) return;
  try {
    const hits = await api(`/api/vault?q=${encodeURIComponent(q)}`);
    $("vault-results").replaceChildren(...(hits.length ? hits.map((h) => el("tr", {},
      el("td", {}, el("span", { class: "tag tested", text: h.source })), el("td", { class: "muted", text: h.where }), el("td", { text: h.text })))
      : [el("tr", {}, el("td", { class: "muted", text: "Nothing found." }))]));
  } catch (err) { $("vault-results").replaceChildren(el("tr", {}, el("td", { class: "fail", text: err.message }))); }
});
async function loadSelftest(run) {
  try {
    const r = run ? await api("/api/selftest", { method: "POST" }) : (await api("/api/selftest")).slice(-1)[0];
    if (r) {
      $("selftest-results").replaceChildren(
        el("li", { class: r.regressions.length ? "fail" : "ok", text: `${r.passed} of ${r.total} checks passed` + (r.regressions.length ? ` · regressions: ${r.regressions.join(", ")}` : "") }),
        ...Object.entries(r.results).map(([n, v]) => el("li", {}, el("span", { class: v.ok ? "ok" : "fail", text: v.ok ? "✓ " : "✗ " }), `${n} (${v.ms} ms)${v.error ? " — " + v.error : ""}`)));
    }
    const rec = await api("/api/tools/record");
    $("tool-record").replaceChildren(...(rec.tools.length ? rec.tools.map((t) => el("tr", {},
      el("td", { text: t.tool }), el("td", { class: t.rate !== null && t.rate < 50 ? "fail" : "muted", text: `${t.ok} of ${t.calls} worked (${t.rate}%)` })))
      : [el("tr", {}, el("td", { class: "muted", text: "No tool has been used yet." }))]));
    const props = await api("/api/proposals");
    $("proposal-list").replaceChildren(...(props.length ? props.map((p) => el("li", {},
      el("strong", { text: p.title }), ` — ${p.evidence} `, el("span", { class: "accent", text: p.action })))
      : [el("li", { class: "muted", text: "Nothing to propose: everything looks fine." })]));
  } catch (e) { $("selftest-results").replaceChildren(el("li", { class: "fail", text: e.message })); }
}
$("selftest-run").addEventListener("click", () => loadSelftest(true));

// ------------------------------------------------------------------ capabilities
async function loadCapabilities() {
  const names = { real: "Works, checked for real", tested: "Works, automated tests", needs: "Works with your key or device", partial: "Partly built", planned: "Not built yet" };
  try {
    const c = await api("/api/capabilities");
    $("cap-summary").replaceChildren(...Object.entries(c.summary).map(([k, n]) => el("span", { class: `tag ${k}`, text: `${names[k] || k}: ${n}` })));
    const groups = {};
    for (const x of c.items) (groups[x.group] ||= []).push(x);
    $("cap-list").replaceChildren(...Object.entries(groups).map(([g, xs]) => el("div", { class: "card cap-group" },
      el("h3", { text: g }),
      el("table", {}, ...xs.map((x) => el("tr", {},
        el("td", {}, el("span", { class: `tag ${x.status}`, text: names[x.status] || x.status })),
        el("td", {}, el("div", { text: x.name }), x.note ? el("div", { class: "muted small", text: x.note }) : null),
        el("td", { class: "muted small", text: x.test ? `Test: ${x.test}` : "" })))))));
  } catch (e) { $("cap-list").textContent = e.message; }
}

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
$("event-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/calendar", { method: "POST", body: { title: $("event-title").value.trim(), when: $("event-when").value.trim() } });
    $("event-title").value = ""; $("event-when").value = ""; $("event-msg").textContent = "Added."; $("event-msg").className = "small ok";
    loadMemory();
  } catch (err) { $("event-msg").textContent = err.message; $("event-msg").className = "small fail"; }
});
$("m-save").addEventListener("click", async () => {
  const body = { host: $("m-host").value.trim(), port: Number($("m-port").value) || 587, security: $("m-security").value,
    user: $("m-user").value.trim(), from_addr: $("m-from").value.trim(),
    imap_host: $("m-imap").value.trim(), imap_port: Number($("m-imap-port").value) || 993 };
  if ($("m-pass").value) body.password = $("m-pass").value;
  try {
    settings = await api("/api/mail", { method: "POST", body });
    $("m-pass").value = "";
    $("m-msg").textContent = "Saved." + (settings.mail_password_set ? " The password is stored protected." : ""); $("m-msg").className = "small ok";
  } catch (err) { $("m-msg").textContent = err.message; $("m-msg").className = "small fail"; }
});

async function loadLocalModels() {
  try {
    const r = await api("/api/local-models");
    $("s-local").textContent = r.running
      ? (r.models.length ? "Local AI models: " + r.models.map((m) => `${m.name} (${m.size_gb} GB)`).join(", ") +
         ". Ask in chat to get or remove one." : "Ollama is running but has no models yet. Ask in chat: \"get the local model llama3.2\".")
      : "Local AI (Ollama) is not running on this computer.";
  } catch { /* offline */ }
}

function loadSettings() {
  if (!settings) return;
  loadLocalModels();
  const m = settings.mail || {};
  $("m-host").value = m.host || ""; $("m-port").value = m.port || 587; $("m-security").value = m.security || "starttls";
  $("m-user").value = m.user || ""; $("m-from").value = m.from_addr || "";
  $("m-imap").value = m.imap_host || ""; $("m-imap-port").value = m.imap_port || 993;
  $("m-pass").placeholder = settings.mail_password_set ? "saved (leave empty to keep)" : "";
  $("s-name").value = settings.assistant_name;
  $("s-callme").value = settings.call_me;
  $("s-notes").value = settings.notes_folder || "";
  $("sync-folder").value = settings.sync_folder || "";
  loadPlugins();
  loadPrompts();
  loadPhone();
  $("s-gh-state").textContent = settings.github_set ? "A token is saved." : "No token yet.";
  api("/api/versions").then((vs) => $("versions-list").replaceChildren(...vs.slice(0, 30).map((v) => el("option", {
    value: String(v.n), text: `${v.good ? "✓ " : ""}${v.n}: ${new Date(v.at * 1000).toLocaleString()} (${v.reason})` })))).catch(() => {});
  $("s-styles").replaceChildren(...settings.talk_styles.map((st) => el("button", {
    class: settings.talk_style === st.id ? "on" : "", role: "radio", "aria-checked": String(settings.talk_style === st.id),
    text: st.label, onclick: () => saveSettings({ talk_style: st.id }, `${st.label}.`) })));
  const cur = settings.talk_styles.find((s) => s.id === settings.talk_style);
  $("s-style-about").textContent = (cur ? cur.about + " " : "") + "Warnings and anything that cannot be undone always stay in full sentences.";
  const active = settings.providers.find((p) => p.id === settings.active_provider);
  $("s-active").textContent = active
    ? (settings.provider ? `Thinking with ${active.label}: ${settings.active_model}` : "Automatic: quick questions go to the fastest brain you have, complex ones to the strongest.")
    : "No AI key yet.";
  $("s-keys").replaceChildren(...settings.providers.map((p) => el("tr", {},
    el("td", { text: p.label }), el("td", { class: p.has_key ? "ok" : "muted", text: p.has_key ? "ready" : "no key" }),
    el("td", {}, p.has_key
      ? el("button", { class: "danger", text: "Remove", onclick: async () => {
          await api("/api/keys", { method: "POST", body: { provider: p.id, key: "" } });
          await refreshStatus(); loadSettings();
        } })
      : el("a", { href: p.key_url, target: "_blank", rel: "noopener noreferrer", text: p.id === "ollama" ? "Get Ollama" : "Get a key" })))));
  fillProviders($("s-key-provider"), false);
  fillProviders($("s-provider"), true);
  $("s-provider").value = settings.provider || "";
  $("s-model").value = settings.model || "";
  $("s-verify").checked = !!settings.verify_answers;
  $("s-simulate").checked = !!settings.simulate;
  $("s-quiet-start").value = settings.quiet_start || "";
  $("s-quiet-end").value = settings.quiet_end || "";
  $("s-home").value = settings.home_place || "";
  $("s-light").checked = store.get("atlas.theme", "dark") === "light";
  $("s-guest").checked = !!settings.guest;
  $("s-proactivity").value = settings.proactivity || "normal";
  $("s-ack").checked = store.get("atlas.ack", "") === "1";
  $("s-clipboard").checked = !!settings.clipboard_history;
  $("s-offline").checked = !!settings.offline;
  $("s-private").checked = !!settings.private_chat;
  $("s-speed").value = settings.speed || "balanced";
  $("s-language").replaceChildren(el("option", { value: "", text: "The language I write in" }),
    ...Object.keys(settings.languages || {}).map((l) => el("option", { value: l, text: l })));
  $("s-language").value = settings.reply_language || "";
  const ROLES = { researcher: "Researcher", writer: "Writer", operator: "Operator", analyst: "Analyst", editor: "Editor" };
  $("s-role-brains").replaceChildren(...Object.entries(ROLES).map(([role, label]) => {
    const sel = el("select", { "aria-label": `Brain for the ${label.toLowerCase()}`, onchange: () => {
      const choice = {};
      for (const s of document.querySelectorAll("#s-role-brains select")) choice[s.dataset.role] = s.value;
      saveSettings({ role_brains: choice }, `${label}: ${sel.value || "automatic"}.`);
    } }, el("option", { value: "", text: "Automatic" }),
      ...settings.providers.filter((p) => p.has_key).map((p) => el("option", { value: p.id, text: p.label })));
    sel.dataset.role = role;
    sel.value = (settings.role_brains || {})[role] || "";
    return el("label", { class: "field small" }, `${label} `, sel);
  }));
  $("s-home-url").value = settings.home_url || "";
  $("s-home-state").textContent = settings.home_url ? (settings.home_token_set ? "Set up, with a token." : "No token yet.") : "Not set up.";
  $("s-folder").textContent = `Settings, memory, missions and the activity log are in ${settings.data_dir}`;
  $("speak").checked = !!settings.voice_replies;
  const vs = voices();
  $("s-voice").replaceChildren(el("option", { value: "", text: "Default voice" }), ...vs.map((v) => el("option", { value: v.name, text: `${v.name} (${v.lang})` })));
  $("s-voice").value = store.get("atlas.voice", "");
  $("s-rate").value = store.get("atlas.rate", "1");
  $("s-cap").value = settings.daily_token_cap || "";
  $("s-groq-limit").value = (settings.daily_limits || {}).groq || "";
  $("s-mission-budget").value = settings.mission_budget || "";
  for (const p of ["anthropic", "openai", "openrouter"]) $("s-price-" + p).value = (settings.prices || {})[p] || "";
  loadUsage();
  loadTrust();
  loadTelegram();
  loadCloud();
}
async function loadCloud() {
  try {
    const c = await api("/api/cloud");
    $("cloud-now").textContent = "Now: " + c.current;
    $("cloud-choice").replaceChildren(el("option", { value: "", text: "The usual place (Documents)" }),
      ...c.folders.map((f) => el("option", { value: f.path, text: f.name + " (" + f.path + ")" })));
    $("cloud-choice").value = c.chosen ? c.chosen.replace(/[\\/]Atlas$/, "") : "";
  } catch { /* offline */ }
}
$("cloud-save").addEventListener("click", async () => {
  try {
    const r = await api("/api/cloud", { method: "POST", body: { path: $("cloud-choice").value } });
    settingsMsg("Atlas's folder is now " + r.current + (r.copied ? " (" + r.copied + " files copied; the old ones are kept)." : "."));
    loadCloud();
  } catch (e) { settingsMsg(e.message, true); }
});
async function loadTelegram() {
  try {
    const t = await api("/api/telegram");
    $("s-tg-state").textContent = !t.set ? "Not set up." : t.paired ? "Paired: your Telegram chat talks to Atlas."
      : "Send this to your bot in Telegram: /pair " + t.code + " (the code changes every 10 minutes).";
    $("s-tg-unpair").disabled = !t.paired;
  } catch { /* offline */ }
}
$("s-tg-save").addEventListener("click", async () => {
  try { await api("/api/telegram", { method: "POST", body: { token: $("s-tg-token").value.trim() } }); $("s-tg-token").value = ""; loadTelegram(); settingsMsg("Telegram saved."); }
  catch (e) { settingsMsg(e.message, true); }
});
$("s-tg-unpair").addEventListener("click", async () => { await api("/api/telegram/pairing", { method: "DELETE" }); loadTelegram(); });
async function loadTrust() {
  try {
    const t = await api("/api/trust");
    $("trust-list").replaceChildren(...t.lookups.map((x) => el("label", { class: "check small" },
      el("input", { type: "checkbox", ...(x.trusted ? { checked: "" } : {}), onchange: async (e) => {
        try { await api("/api/trust", { method: "POST", body: { tool: x.tool, trusted: e.target.checked } }); settingsMsg(e.target.checked ? x.label + ": no longer asks." : x.label + ": asks again."); }
        catch (err) { settingsMsg(err.message, true); }
      } }),
      " " + x.label + (x.allowed || x.denied ? " (allowed " + x.allowed + ", refused " + x.denied + ")" : ""))));
  } catch { /* offline */ }
}
async function loadUsage() {
  try {
    const u = await api("/api/usage");
    const n = (x) => Number(x).toLocaleString();
    $("usage-today").replaceChildren(...(u.today.length ? u.today.map((b) => el("tr", {},
      el("td", { text: b.label }), el("td", { text: n(b.calls) }), el("td", { text: n(b.tokens_in) + " / " + n(b.tokens_out) }),
      el("td", { text: b.cost === null ? "-" : "$" + b.cost.toFixed(4) }),
      el("td", { class: b.blocked ? "warn" : "muted", text: b.blocked ? "Skipped: " + b.blocked : "" })))
      : [el("tr", {}, el("td", { class: "muted", colspan: "5", text: "No AI answers yet today." }))]));
    const days = Object.entries(u.week);
    $("usage-week").textContent = days.length ? "Last 7 days: " + days.map(([d, v]) => d.slice(5) + " " + n(v.calls) + " answers").join(", ") : "";
    if (u.daily_token_cap) $("usage-week").textContent += " · Paid brains today: " + n(u.paid_tokens_today) + " of " + n(u.daily_token_cap) + " tokens.";
    $("usage-tasks").replaceChildren(...u.tasks.map((t) => el("li", { text: t.task + ": " + n(t.calls) + " answers, " + n(t.tokens) + " tokens (" + t.brains.join(", ") + ")" })));
  } catch { /* offline */ }
}
$("s-limits-save").addEventListener("click", () => {
  const num = (id) => Math.max(0, Number($(id).value) || 0);
  const prices = {};
  for (const p of ["anthropic", "openai", "openrouter"]) if (num("s-price-" + p)) prices[p] = num("s-price-" + p);
  const groq = Math.round(num("s-groq-limit"));
  saveSettings({ daily_token_cap: Math.round(num("s-cap")), daily_limits: groq ? { groq } : {}, prices,
                 mission_budget: Math.round(num("s-mission-budget")) }, "Limits saved.");
});
$("s-names-save").addEventListener("click", () => saveSettings({ assistant_name: $("s-name").value.trim() || "Atlas", call_me: $("s-callme").value.trim() }));
$("s-update").addEventListener("click", async () => {
  const msg = $("s-update-msg");
  msg.className = "small muted"; msg.textContent = "Checking…";
  try {
    const r = await api("/api/updates");
    const parts = [r.message];
    msg.className = r.newer ? "small ok" : "small muted";
    msg.replaceChildren(document.createTextNode(parts.join(" ")));
    for (const [label, url] of [["Download the installer", r.installer], ["What changed", r.page]]) {
      if (r.newer && url) msg.append(" ", el("a", { href: url, target: "_blank", rel: "noopener noreferrer", text: label }));
    }
    if (r.newer) {
      msg.append(" ", el("button", { id: "s-update-now", text: "Update now", onclick: async () => {
        if (!confirm(`Update to Atlas ${r.latest}? Atlas closes, installs, checks itself and opens again; if anything fails, this version is put back.`)) return;
        try { const u = await api("/api/updates/install", { method: "POST" }); msg.className = "small ok"; msg.textContent = u.note; }
        catch (e) { msg.className = "small error"; msg.textContent = e.message; }
      } }));
    }
    if (r.last_update && r.last_update.note) {
      msg.append(el("div", { class: r.last_update.ok ? "small ok" : "small error", text: `Last update: ${r.last_update.note}` }));
    }
  } catch (e) { msg.className = "small error"; msg.textContent = e.message; }
});
for (const dir of ["push", "pull"]) {
  $(`sync-${dir}`).addEventListener("click", async () => {
    const msg = $("backup-msg");
    if (dir === "pull" && !confirm("Take the copy from the sync folder? What is here now is backed up first.")) return;
    try {
      const r = await api("/api/sync", { method: "POST", body: { direction: dir, folder: $("sync-folder").value.trim() } });
      msg.className = "small ok"; msg.textContent = r.note;
    } catch (e) { msg.className = "small error"; msg.textContent = e.message; }
  });
}
async function goBack(body) {
  const msg = $("backup-msg");
  if (!confirm("Go back to that setup? What is there now is kept as a version, so this can be undone.")) return;
  try { const r = await api("/api/versions/restore", { method: "POST", body }); msg.className = "small ok"; msg.textContent = r.note; loadSettings(); }
  catch (e) { msg.className = "small error"; msg.textContent = e.message; }
}
$("versions-good").addEventListener("click", () => goBack({}));
$("versions-go").addEventListener("click", () => goBack({ n: Number($("versions-list").value) }));
function renderPhone(r) {
  $("ph-on").checked = r.on; $("ph-port").value = r.port; $("ph-detail").hidden = !r.on;
  $("ph-msg").textContent = r.error || "";
  $("ph-urls").textContent = r.on ? (r.urls.length ? "On your phone, open: " + r.urls.map((u) => `${u.url} (${u.kind})`).join(" or ")
    : "No home-network address found: connect this computer to Wi-Fi or install Tailscale.") : "";
  $("ph-fp").textContent = r.certificate ? `Certificate fingerprint (check it on the phone when installing): ${r.certificate.fingerprint}` : "";
  $("ph-devices").replaceChildren(...r.devices.map((d) => el("li", {},
    el("strong", { text: d.name }), ` (${d.kind}, last seen ${new Date(d.last_seen * 1000).toLocaleString()}) `,
    el("label", { class: "check small" }, el("input", { type: "checkbox", checked: d.can_approve, onchange: (e) => phoneDevice(d.id, "rights", { can_approve: e.target.checked }) }), " may approve Atlas's requests"),
    el("label", { class: "check small" }, el("input", { type: "checkbox", checked: d.can_view_screen, onchange: (e) => phoneDevice(d.id, "rights", { can_view_screen: e.target.checked }) }), " may see the screen"),
    el("button", { class: "small-btn danger", text: "Remove", onclick: () => { if (confirm(`Remove ${d.name}? It will need a new code to come back.`)) phoneDevice(d.id, "remove", {}); } }))));
}
async function phoneDevice(id, action, body) {
  try { renderPhone(await api(`/api/phone/devices/${id}/${action}`, { method: "POST", body })); } catch (e) { $("ph-msg").textContent = e.message; }
}
async function loadPhone() { try { renderPhone(await api("/api/phone")); } catch { /* offline */ } }
$("ph-on").addEventListener("change", async () => {
  $("ph-msg").textContent = $("ph-on").checked ? "Starting…" : "";
  try { renderPhone(await api("/api/phone", { method: "POST", body: { on: $("ph-on").checked, port: Number($("ph-port").value) || 8766 } })); }
  catch (e) { $("ph-msg").textContent = e.message; $("ph-on").checked = false; }
});
$("ph-pair").addEventListener("click", async () => {
  try {
    const r = await api("/api/phone/pair", { method: "POST" });
    renderPhone(r);
    const box = el("div", {});
    if (r.qr) { const img = el("img", { alt: "QR code to pair your phone", width: 180, height: 180 }); img.src = "data:image/svg+xml;utf8," + encodeURIComponent(r.qr.replace(/^data:image\/svg\+xml[^,]*,/, "")); box.append(img); }
    $("ph-code").replaceChildren(box, el("div", {}, el("div", { class: "big", text: r.code }),
      el("div", { class: "muted small", text: "Type this code on your phone within 5 minutes, or scan the QR code. It works once." })));
  } catch (e) { $("ph-msg").textContent = e.message; }
});
// ------------------------------------------------------------------ Caribbean voices (with consent)
const voice = { info: null, speaker: null, i: 0, rec: null, chunks: [], blob: null, started: 0 };
async function loadVoices() {
  try {
    voice.info = await api("/api/speech");
    $("v-consent-text").textContent = voice.info.consent;
    if (!$("v-variety").options.length) {
      $("v-variety").replaceChildren(...voice.info.varieties.map((v) => el("option", { value: v, text: v })));
      $("v-age").replaceChildren(...voice.info.ages.map((v) => el("option", { value: v, text: v })));
      $("v-age").value = "18-29";
    }
    $("v-speakers").replaceChildren(...(voice.info.speakers.length ? voice.info.speakers.map((s) => el("li", {},
      el("strong", { text: s.label }), ` — ${s.variety}${s.place ? ", " + s.place : ""}, ${s.age}; ${s.recorded} of ${s.of} sentences` +
        (s.share ? "; agreed to sharing" : "; not shared") + " ",
      el("button", { class: "small-btn", text: "Record", onclick: () => startSpeaker(s) }),
      el("button", { class: "small-btn danger", text: "Delete", onclick: async () => {
        if (!confirm(`Delete ${s.label}'s consent and all their recordings? This cannot be undone.`)) return;
        await api(`/api/speech/speakers/${s.id}/delete`, { method: "POST" }); $("v-record").hidden = true;
        await loadVoices(); $("v-add").focus(); } })))  // keyboard focus is not lost with the removed row
      : [el("li", { class: "muted", text: "No speakers yet." })]));
  } catch (e) { toast(e.message); }
}
$("v-add").addEventListener("click", () => { $("v-consent").hidden = false; $("v-record").hidden = true; $("v-agree").checked = false; $("v-share").checked = false; $("v-signature").value = ""; });
$("v-consent-cancel").addEventListener("click", () => { $("v-consent").hidden = true; });
$("v-age").addEventListener("change", () => { $("v-guardian-row").hidden = $("v-age").value !== "under 18"; });
$("v-consent-go").addEventListener("click", async () => {
  if (!$("v-agree").checked) { $("v-consent-msg").textContent = "Nothing is recorded without consent: read it and tick the box."; return; }
  if ($("v-signature").value.trim().length < 2) { $("v-consent-msg").textContent = "Type the speaker's name as their signature."; return; }
  try {
    const s = await api("/api/speech/speakers", { method: "POST", body: { signature: $("v-signature").value, label: $("v-label").value,
      variety: $("v-variety").value, place: $("v-place").value, age: $("v-age").value, agree: $("v-agree").checked,
      share: $("v-share").checked, guardian: $("v-guardian").value } });
    $("v-consent").hidden = true; await loadVoices(); startSpeaker({ ...s, recorded: 0 });
  } catch (e) { $("v-consent-msg").textContent = e.message; }
});
async function startSpeaker(s) {
  const d = await api(`/api/speech/speakers/${s.id}`);
  voice.speaker = d;
  const left = voice.info.prompts.findIndex((p) => !d.recordings[p.id]);
  voice.i = left < 0 ? 0 : left;
  $("v-record").hidden = false; $("v-who").textContent = `Recording: ${d.label} (${d.variety})`;
  showPrompt();
}
function showPrompt() {
  const p = voice.info.prompts[voice.i];
  $("v-prompt").textContent = p.text;
  $("v-progress").textContent = `Sentence ${voice.i + 1} of ${voice.info.prompts.length}` + (voice.speaker.recordings[p.id] ? " (recorded already: recording again replaces it)" : "");
  $("v-play").hidden = true; $("v-said-row").hidden = true; $("v-save-row").hidden = true; $("v-said").value = ""; $("v-rec-msg").textContent = "";
  voice.blob = null;
}
$("v-rec").addEventListener("click", async () => {
  if (voice.rec) { voice.rec.stop(); return; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
    const type = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
    const r = new MediaRecorder(stream, type ? { mimeType: type } : {});
    voice.chunks = []; voice.started = Date.now();
    r.ondataavailable = (e) => { if (e.data.size) voice.chunks.push(e.data); };
    r.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      voice.blob = new Blob(voice.chunks, { type: r.mimeType || type || "audio/webm" });
      voice.rec = null; $("v-rec").textContent = "● Record"; $("v-rec").classList.remove("danger");
      $("v-play").src = URL.createObjectURL(voice.blob); $("v-play").hidden = false;
      $("v-said-row").hidden = false; $("v-save-row").hidden = false;
      $("v-rec-msg").textContent = `${((Date.now() - voice.started) / 1000).toFixed(1)} s recorded. Listen back, then keep it or record again.`;
    };
    voice.rec = r; r.start();
    $("v-rec").textContent = "■ Stop"; $("v-rec").classList.add("danger"); $("v-rec-msg").textContent = "Recording… read the sentence the way you normally talk.";
  } catch (e) { $("v-rec-msg").textContent = "The microphone could not start: " + e.message; }
});
$("v-again").addEventListener("click", showPrompt);
$("v-skip").addEventListener("click", () => { voice.i = (voice.i + 1) % voice.info.prompts.length; showPrompt(); });
$("v-save").addEventListener("click", async () => {
  if (!voice.blob) return;
  const buf = new Uint8Array(await voice.blob.arrayBuffer());
  let bin = ""; for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  const p = voice.info.prompts[voice.i];
  try {
    await api(`/api/speech/speakers/${voice.speaker.id}/recordings`, { method: "POST", body: { prompt: p.id,
      mime: voice.blob.type || "audio/webm", data: btoa(bin), said: $("v-said").value, seconds: (Date.now() - voice.started) / 1000 } });
    voice.speaker.recordings[p.id] = true;
    loadVoices();
    voice.i = (voice.i + 1) % voice.info.prompts.length; showPrompt();
    toast("Kept. Next sentence.");
  } catch (e) { $("v-rec-msg").textContent = e.message; }
});
async function promptAct(name, action) {
  try { renderPrompts(await api(`/api/prompts/${name}/${action}`, { method: "POST" })); }
  catch (e) { $("prompts-msg").textContent = e.message; }
}
function renderPrompts(r) {
  $("prompts-msg").textContent = r.running ? `Tuning "${r.running}"… (a local brain can take a while)` : (r.last ? r.last.outcome : "");
  $("prompts-list").replaceChildren(...r.prompts.map((p) => {
    const w = p.proposal;
    return el("li", {},
      el("strong", { text: p.name }), ` — ${p.about} `, p.tuned ? el("span", { class: "tag tested", text: "tuned" }) : null,
      el("div", { class: "row" },
        el("button", { class: "small-btn", text: "Tune now", disabled: !!r.running, onclick: () => promptAct(p.name, "tune") }),
        p.tuned ? el("button", { class: "small-btn", text: "Back to the built-in one", onclick: () => promptAct(p.name, "reset") }) : null),
      w ? el("div", { class: "card" },
        el("div", { text: `A better version: ${w.score.score} of ${w.score.of} tests (the one in use: ${w.baseline.score} of ${w.baseline.of}).` }),
        el("ul", {}, ...w.score.results.map((t) => el("li", { class: t.ok ? "ok" : "warn", text: (t.ok ? "✓ " : "✗ ") + t.test + ": " + t.why }))),
        el("pre", { class: "small", text: w.text }),
        el("div", { class: "row" },
          el("button", { text: "Approve this version", onclick: () => promptAct(p.name, "approve") }),
          el("button", { class: "small-btn", text: "Reject", onclick: () => promptAct(p.name, "reject") }))) : null);
  }));
  if (r.running) setTimeout(loadPrompts, 4000);
}
async function loadPrompts() {
  try { renderPrompts(await api("/api/prompts")); } catch { /* offline */ }
}
async function loadPlugins() {
  try {
    const r = await api("/api/plugins");
    $("plugins-folder").textContent = `Folder: ${r.folder}`;
    const label = { on: "on", new: "new: off until you approve it", changed: "changed since you approved it: off" };
    $("plugins-list").replaceChildren(...(r.plugins.length ? r.plugins.map((p) => el("li", {},
      el("strong", { text: p.file }), ` (${label[p.state]}) `,
      p.state === "on"
        ? el("button", { class: "small-btn", text: "Turn off", onclick: async () => { await api(`/api/plugins/${p.name}/off`, { method: "POST" }); loadPlugins(); } })
        : el("button", { class: "small-btn", text: "Approve", onclick: async () => {
            if (!confirm(`Approve ${p.file}? It runs as code on this computer. Only approve plugins you wrote or trust.`)) return;
            const res = await api(`/api/plugins/${p.name}/approve`, { method: "POST" });
            if (res.problems.length) toast("Plugin problem: " + res.problems.join("; "));
            loadPlugins();
          } })))
      : [el("li", { class: "muted", text: "No plugins yet." })]));
  } catch { /* offline */ }
}
$("s-gh-save").addEventListener("click", async () => {
  try {
    const r = await api("/api/github", { method: "POST", body: { token: $("s-gh-token").value.trim() } });
    $("s-gh-token").value = "";
    $("s-gh-state").textContent = r.set ? "Saved. Ask Atlas about your issues or pull requests." : "Removed.";
  } catch (e) { $("s-gh-state").textContent = e.message; }
});
$("s-notes-save").addEventListener("click", () => saveSettings({ notes_folder: $("s-notes").value.trim() },
  $("s-notes").value.trim() ? "Atlas will use your notes there." : "No notes folder now."));
$("s-jarvis").addEventListener("click", () => saveSettings({ assistant_name: "JARVIS", call_me: "sir" }, "JARVIS it is, sir."));
$("s-brain-test").addEventListener("click", async () => {
  const provider = $("s-provider").value || (settings && settings.active_provider) || "";
  if (!provider) { settingsMsg("Pick a brain first.", true); return; }
  $("s-brain-trial").replaceChildren(el("li", { class: "muted", text: "Testing… (a local brain can take a few minutes)" }));
  try {
    const r = await api("/api/brains/test", { method: "POST", body: { provider, model: $("s-model").value.trim() } });
    $("s-brain-trial").replaceChildren(
      el("li", {}, el("strong", { text: r.label + " (" + r.model + "): " + r.passed + " of " + r.total + ". " + r.verdict }),
        el("span", { class: "muted", text: " " + r.seconds + " s" })),
      ...r.checks.map((c) => el("li", { class: c.ok ? "ok" : "warn", text: (c.ok ? "✓ " : "✗ ") + c.name + ": " + c.detail + " (" + c.seconds + " s)" })));
  } catch (e) { $("s-brain-trial").replaceChildren(el("li", { class: "warn", text: e.message })); }
});
$("s-brain-save").addEventListener("click", () => saveSettings({ provider: $("s-provider").value, model: $("s-model").value.trim() }));
$("s-verify").addEventListener("change", () => saveSettings({ verify_answers: $("s-verify").checked }));
$("s-simulate").addEventListener("change", () => saveSettings({ simulate: $("s-simulate").checked },
  $("s-simulate").checked ? "Simulation mode on: nothing that needs permission will run." : "Simulation mode off."));
$("s-home-assistant-save").addEventListener("click", async () => {
  const token = $("s-home-token").value.trim();
  try {
    await api("/api/home", { method: "POST", body: { url: $("s-home-url").value.trim(), ...(token ? { token } : {}) } });
    $("s-home-token").value = "";
    await refreshStatus(); loadSettings(); settingsMsg("Home Assistant saved.");
  } catch (e) { settingsMsg(e.message, true); }
});
$("s-copy-log").addEventListener("click", async () => {
  try {
    const r = await fetch("/api/log");
    const text = await r.text();
    await navigator.clipboard.writeText(text);
    $("s-log-msg").textContent = "Copied (" + text.split("\n").length + " lines, keys removed). Paste it where you ask for help.";
  } catch (e) { $("s-log-msg").textContent = "Could not copy: " + e.message; }
});
$("s-offline").addEventListener("change", () => saveSettings({ offline: $("s-offline").checked },
  $("s-offline").checked ? "Offline: only the AI on this computer; nothing goes online." : "Online again."));
$("s-private").addEventListener("change", async () => {
  await saveSettings({ private_chat: $("s-private").checked },
    $("s-private").checked ? "Private conversation: nothing is kept." : "Private conversation ended; nothing was kept.");
  $("messages").replaceChildren();
});
$("s-language").addEventListener("change", () => saveSettings({ reply_language: $("s-language").value },
  $("s-language").value ? "Atlas will reply in " + $("s-language").value + "." : "Atlas will reply in your language."));
$("s-speed").addEventListener("change", () => saveSettings({ speed: $("s-speed").value }));
$("s-clipboard").addEventListener("change", () => saveSettings({ clipboard_history: $("s-clipboard").checked },
  $("s-clipboard").checked ? "Clipboard history on (in memory only)." : "Clipboard history off and forgotten."));
$("s-ack").addEventListener("change", () => { store.set("atlas.ack", $("s-ack").checked ? "1" : ""); settingsMsg("Saved."); });
$("s-proactivity").addEventListener("change", () => saveSettings({ proactivity: $("s-proactivity").value },
  { quiet: "Atlas will keep quiet.", normal: "Suggestions will wait on Home.", eager: "Atlas will speak up once a day." }[$("s-proactivity").value]));
$("s-guest").addEventListener("change", () => saveSettings({ guest: $("s-guest").checked },
  $("s-guest").checked ? "Guest mode on: your personal things are off limits." : "Guest mode off."));
$("s-quiet-save").addEventListener("click", () => {
  const a = $("s-quiet-start").value, b = $("s-quiet-end").value;
  if (!!a !== !!b) { settingsMsg("Give both times, or leave both empty.", true); return; }
  saveSettings({ quiet_start: a, quiet_end: b }, a ? `Quiet from ${a} to ${b}.` : "No quiet hours.");
});
$("s-home-save").addEventListener("click", () => saveSettings({ home_place: $("s-home").value.trim() },
  $("s-home").value.trim() ? "Your briefing will include the weather there." : "No weather in the briefing."));
$("backup-now").addEventListener("click", async () => {
  try { const r = await api("/api/backups", { method: "POST", body: {} }); $("backup-msg").textContent = `Backed up: ${r.name} (${r.backups.length} backups kept).`; }
  catch (e) { $("backup-msg").textContent = e.message; }
});
$("import-file").addEventListener("change", async () => {
  const f = $("import-file").files[0];
  if (!f) return;
  if (!confirm(`Import ${f.name}? What Atlas knows now is backed up first.`)) return;
  const bytes = new Uint8Array(await f.arrayBuffer());
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  try {
    const r = await api("/api/import", { method: "POST", body: { zip: btoa(bin) } });
    $("backup-msg").textContent = `Imported ${r.imported.length} files (the earlier state is in ${r.backup_before}). ${r.note}`;
  } catch (e) { $("backup-msg").textContent = e.message; }
  $("import-file").value = "";
});
$("s-voice").addEventListener("change", () => store.set("atlas.voice", $("s-voice").value));
$("s-rate").addEventListener("change", () => store.set("atlas.rate", $("s-rate").value));
$("s-voice-test").addEventListener("click", () => speak(`Hello, I am ${settings ? settings.assistant_name : "Atlas"}.`));
if ("speechSynthesis" in window) window.speechSynthesis.onvoiceschanged = () => { if (page === "settings") loadSettings(); };
$("s-key-save").addEventListener("click", async () => {
  try {
    await api("/api/keys", { method: "POST", body: { provider: $("s-key-provider").value, key: $("s-key").value.trim() } });
    $("s-key").value = "";
    await refreshStatus(); loadSettings();
    settingsMsg("Key saved.");
  } catch (e) { settingsMsg(e.message, true); }
});

$("erase-go").addEventListener("click", async () => {
  const what = [...document.querySelectorAll("#erase-what input:checked")].map((i) => i.value);
  if (!what.length) { settingsMsg("Choose what to erase first.", true); return; }
  if (!confirm(`Erase ${what.join(", ")}? This cannot be undone.`)) return;
  try {
    const r = await api("/api/privacy/erase", { method: "POST", body: { what } });
    document.querySelectorAll("#erase-what input").forEach((i) => { i.checked = false; });
    if (r.erased.includes("conversations")) $("messages").replaceChildren();
    settingsMsg(`Erased: ${r.erased.join(", ")}.`);
  } catch (e) { settingsMsg(e.message, true); }
});

// ------------------------------------------------------------------ activity
async function loadUndo() {
  const items = await api("/api/undo");
  $("undo-list").replaceChildren(...(items.length ? items.map((c) => el("tr", {},
    el("td", { class: "muted", text: new Date(c.at * 1000).toLocaleString() }), el("td", { text: c.what })))
    : [el("tr", {}, el("td", { class: "muted", text: "No changes to undo." }))]));
  $("undo-last").disabled = !items.length;
}
$("undo-last").addEventListener("click", async () => {
  try {
    const r = await api("/api/undo", { method: "POST" });
    $("undo-msg").textContent = r.done; $("undo-msg").className = "small ok";
  } catch (e) { $("undo-msg").textContent = e.message; $("undo-msg").className = "small fail"; }
  loadActivity();
});
$("activity-filter").addEventListener("change", () => loadActivity());
$("activity-search").addEventListener("input", () => loadActivity());
async function loadActivity() {
  try {
    await loadUndo();
    const rows = await api("/api/activity");
    const kind = $("activity-filter").value, q = $("activity-search").value.trim().toLowerCase();
    const keep = (r) => {
      const d = r.detail || {};
      if (kind === "tools" && !r.action.startsWith("tool.")) return false;
      if (kind === "permissions" && !r.action.startsWith("approval.") && !r.action.startsWith("trust.")) return false;
      if (kind === "problems" && !(d.ok === false || /denied|error|alert|tripwire|stopped|failed/.test(r.action))) return false;
      return !q || (r.action + " " + JSON.stringify(d)).toLowerCase().includes(q);
    };
    $("activity").replaceChildren(...rows.filter(keep).map((r) => {
      const d = r.detail || {};
      const text = r.action === "tool.done" ? (d.ok ? "✓ " : "✗ ") + d.tool + " → " + (d.output || "")
        : r.action === "tool.run" ? d.tool + "(" + JSON.stringify(d.arguments || {}) + ")" + (d.trusted ? " · trusted lookup" : "")
        : JSON.stringify(d);
      return el("tr", { class: d.ok === false ? "warn" : "" },
        el("td", { class: "muted", text: new Date(r.at * 1000).toLocaleString() }),
        el("td", { text: r.action }),
        el("td", { class: r.action.startsWith("tool.") ? "mono" : "muted", text }));
    }));
  } catch { /* offline */ }
}

// ------------------------------------------------------------------ turn off
$("turn-off").addEventListener("click", async () => {
  if (!confirm("Turn Atlas off?")) return;
  timers.forEach(clearInterval);  // nothing to ask a server that is gone
  atlasOff = true;
  if (rec) rec.stop();
  stopSpeaking();
  try { await api("/api/quit", { method: "POST" }); } catch { /* already stopping */ }
  // Cover the page rather than removing it: updates that were already on their way then land harmlessly.
  document.body.append(el("div", { class: "off-screen" }, el("div", {}, el("h2", { text: "Atlas is off" }),
    el("p", { class: "muted", text: "You can close this window. Start Atlas again from its desktop icon." }))));
});

// ------------------------------------------------------------------ first-time tour
const TOUR = [
  ["Welcome to Atlas", "A quick look around: seven short stops. Atlas runs on this computer and asks before it does anything that matters.", null],
  ["Home", "Your day at a glance: reminders, the briefing, and what Atlas did while you were away.", "home"],
  ["Chat", "Ask anything, by typing or with the microphone. Atlas uses its tools (files, web, calendar…) and says where answers came from.", "chat"],
  ["Missions", "Give Atlas a bigger job. It plans the steps, does them, checks the result itself, and reports honestly.", "missions"],
  ["Permissions", "Anything that changes files, sends something or goes online waits here for your yes or no.", "approvals"],
  ["Memory", "What Atlas remembers about you. You can read, correct or delete every item.", "memory"],
  ["Stop everything", "One press (or Ctrl+Alt+X) stops every mission and action until you unlock. Ctrl+K opens the command palette.", "stop"],
];
let tourAt = 0;
function tourSpot(on) {
  document.querySelectorAll(".tour-spot").forEach((e) => e.classList.remove("tour-spot"));
  if (!on) return;
  const key = TOUR[tourAt][2];
  const target = key === "stop" ? $("stop-all") : key ? document.querySelector(`.tab[data-page="${key}"]`) : null;
  if (target) target.classList.add("tour-spot");
}
function tourShow() {
  const [title, text] = TOUR[tourAt];
  $("tour-count").textContent = `${tourAt + 1} of ${TOUR.length}`;
  $("tour-title").textContent = title;
  $("tour-text").textContent = text;
  $("tour-back").disabled = tourAt === 0;
  $("tour-next").textContent = tourAt === TOUR.length - 1 ? "Done" : "Next";
  $("tour").classList.remove("hidden");
  tourSpot(true);
}
function tourEnd() { store.set("atlas.toured", "1"); $("tour").classList.add("hidden"); tourSpot(false); }
function startTour() { tourAt = 0; tourShow(); }
$("tour-next").addEventListener("click", () => { if (tourAt >= TOUR.length - 1) tourEnd(); else { tourAt++; tourShow(); } });
$("tour-back").addEventListener("click", () => { if (tourAt > 0) { tourAt--; tourShow(); } });
$("tour-skip").addEventListener("click", tourEnd);

// ------------------------------------------------------------------ the writing room
let writing = { name: "", timer: null, suggestion: "", dirty: false };
function countWords() {
  const words = $("w-text").value.split(/\s+/).filter(Boolean).length;
  $("w-count").textContent = words.toLocaleString() + " words · about " + Math.max(1, Math.round(words / 230)) + " min to read";
}
async function loadWriting(pick) {
  $("w-text").readOnly = true;  // while a piece loads, nothing typed can be lost under it
  try { await openPiece(pick); } finally { $("w-text").readOnly = false; }
}
async function openPiece(pick) {
  const mine = writing.loadId = (writing.loadId || 0) + 1;  // only the newest load may change what is shown
  let list = [];
  try { list = await api("/api/write"); } catch { return; }
  if (!list.length && !pick) {
    await api("/api/write", { method: "PUT", body: { name: "My first piece", text: "" } });
    list = await api("/api/write");
  }
  if (mine !== writing.loadId || !list.length) return;
  const name = pick || writing.name || list[0].name;
  $("w-pieces").replaceChildren(...list.map((x) => el("option", { value: x.name, text: x.name + " (" + x.words + " words)" })));
  $("w-pieces").value = name;
  clearTimeout(writing.timer);
  writing.dirty = false;  // nothing unsaved belongs to the piece being opened
  const r = await api("/api/write/" + encodeURIComponent(name));
  if (mine !== writing.loadId) return;
  writing.name = r.name;
  $("w-text").value = r.text;
  $("w-saved").textContent = "";
  countWords();
}
async function saveWriting() {
  if (!writing.name || !writing.dirty) return;  // only real edits to the piece that is open are saved
  clearTimeout(writing.timer);
  writing.dirty = false;
  try {
    const r = await api("/api/write", { method: "PUT", body: { name: writing.name, text: $("w-text").value } });
    $("w-saved").textContent = r.saved ? "Saved." : "";
  } catch (e) { $("w-saved").textContent = e.message; }
}
$("w-text").addEventListener("input", () => {
  writing.dirty = true;
  countWords();
  $("w-saved").textContent = "…";
  clearTimeout(writing.timer);
  writing.timer = setTimeout(saveWriting, 800);  // saved as you go
});
$("w-pieces").addEventListener("change", async () => { await saveWriting(); loadWriting($("w-pieces").value); });
$("w-create").addEventListener("click", async () => {
  const name = $("w-new").value.trim();
  if (!name) return;
  await saveWriting();
  try { await api("/api/write", { method: "PUT", body: { name, text: "" } }); $("w-new").value = ""; loadWriting(name); }
  catch (e) { toast(e.message); }
});
async function writingHelp(kind) {
  await saveWriting();
  $("w-help").classList.remove("hidden");
  $("w-help-actions").classList.toggle("hidden", true);
  $("w-help-text").replaceChildren(el("p", { class: "muted", text: kind === "continue" ? "Writing on…" : "Reading your piece…" }));
  try {
    const r = await api("/api/write/help", { method: "POST", body: { text: $("w-text").value, kind } });
    writing.suggestion = kind === "continue" ? r.text : "";
    $("w-help-text").replaceChildren(formatted(r.text));
    $("w-help-actions").classList.toggle("hidden", kind !== "continue");
  } catch (e) { $("w-help-text").replaceChildren(el("p", { class: "warn", text: e.message })); }
}
$("w-continue").addEventListener("click", () => writingHelp("continue"));
$("w-critique").addEventListener("click", () => writingHelp("critique"));
$("w-accept").addEventListener("click", () => {
  const t = $("w-text");
  t.value = t.value.replace(/\s*$/, "") + "\n\n" + writing.suggestion + "\n";
  $("w-help").classList.add("hidden");
  countWords();
  writing.dirty = true;
  saveWriting();
});
$("w-discard").addEventListener("click", () => $("w-help").classList.add("hidden"));
$("w-read").addEventListener("click", () => speak($("w-text").value));

// ------------------------------------------------------------------ start
refreshStatus().then(() => {
  loadTranscript();
  pollStopped();
  if (settings) $("speak").checked = !!settings.voice_replies;
  show(settings && settings.active_provider ? "home" : "chat");
  if (settings && settings.active_provider && store.get("atlas.toured", "") !== "1") startTour();  // after the welcome
});
const timers = [
  setInterval(pollApprovals, 1000),
  setInterval(pollStopped, 5000),
  setInterval(pollReminders, 15000),
  setInterval(refreshStatus, 15000),
  setInterval(() => { if (page === "home") loadHome(); if (page === "missions") loadMissions(); }, 4000),
];
