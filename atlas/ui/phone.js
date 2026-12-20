// Atlas on the phone. The device key lives only in this browser's storage; every request carries it.
"use strict";
const $ = (id) => document.getElementById(id);
const KEY = "atlas_device_key";
const QUEUE = "atlas_offline_queue";
let me = null;

function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids) if (k) e.append(k);
  return e;
}

async function api(path, opts = {}) {
  const headers = { "content-type": "application/json" };
  const key = localStorage.getItem(KEY);
  if (key) headers.authorization = "Bearer " + key;
  const r = await fetch(path, { method: opts.method || "GET", headers, body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (r.status === 401) { localStorage.removeItem(KEY); show(); throw new Error("This phone is no longer paired."); }
  if (!r.ok) { let d = r.statusText; try { d = (await r.json()).detail || d; } catch { /* not JSON */ } throw new Error(d); }
  return (r.headers.get("content-type") || "").includes("json") ? r.json() : r.blob();
}

function say(who, text, cls = "") {
  $("p-log").append(el("div", { class: "phone-msg " + who + " " + cls, text }));
  $("p-log").scrollTop = $("p-log").scrollHeight;
}

// ------------------------------------------------------------------ offline queue (idea 49)
function queue() { try { return JSON.parse(localStorage.getItem(QUEUE) || "[]"); } catch { return []; } }
function setQueue(q) { localStorage.setItem(QUEUE, JSON.stringify(q)); $("p-queue").textContent = q.length ? `${q.length} waiting to send when you are back online.` : ""; }
async function flush() {
  let q = queue();
  while (q.length && navigator.onLine) {
    const text = q[0];
    try { const r = await api("/api/chat", { method: "POST", body: { text } }); say("atlas", r.answer); }
    catch (e) { if (e instanceof TypeError) break; say("atlas", e.message, "warn"); }
    q = queue().slice(1); setQueue(q);
  }
}
window.addEventListener("online", flush);

async function send() {
  const text = $("p-text").value.trim();
  if (!text) return;
  $("p-text").value = "";
  say("me", text);
  if (!navigator.onLine) { setQueue([...queue(), text]); return; }
  $("p-status").textContent = "Atlas is working…";
  try { const r = await api("/api/chat", { method: "POST", body: { text } }); say("atlas", r.answer); }
  catch (e) {
    if (e instanceof TypeError) { setQueue([...queue(), text]); }  // the network went away: keep it for later
    else say("atlas", e.message, "warn");
  } finally { $("p-status").textContent = ""; }
}

// ------------------------------------------------------------------ approvals, files, screen
async function approvals() {
  if (!me || !me.can_approve) return;
  try {
    const list = await api("/api/approvals");
    $("p-approvals").hidden = !list.length;
    $("p-approval-list").replaceChildren(...list.map((a) => el("li", {}, el("div", { text: a.explain }),
      el("div", { class: "row" },
        el("button", { text: "Allow", onclick: () => decide(a.id, true) }),
        el("button", { class: "danger", text: "Don't allow", onclick: () => decide(a.id, false) })))));
  } catch { /* offline */ }
}
async function decide(id, allow) { try { await api(`/api/approvals/${id}`, { method: "POST", body: { allow } }); } catch (e) { say("atlas", e.message, "warn"); } approvals(); }

async function files() {
  try {
    const list = await api("/api/files");
    $("p-files").replaceChildren(...(list.length ? list.map((f) => el("li", {}, el("button", { class: "small-btn", text: `${f.name} (${Math.ceil(f.bytes / 1024)} KB)`,
      onclick: async () => { const b = await api(`/api/files/${encodeURIComponent(f.name)}`); const a = el("a", { href: URL.createObjectURL(b), download: f.name }); a.click(); } })))
      : [el("li", { class: "muted", text: "Nothing yet. Ask Atlas on your computer to send a file to your phone." })]));
  } catch { /* offline */ }
}

function b64(buf) {
  let s = ""; const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
async function upload(name, blob, text = "", url = "") {
  const data = blob ? b64(await blob.arrayBuffer()) : "";
  return api("/api/upload", { method: "POST", body: { name, data, text, url } });
}
async function shareNow() {
  const f = $("p-file").files[0]; const note = $("p-note").value.trim();
  if (!f && !note) return;
  $("p-share-msg").textContent = "Sending…";
  try {
    const r = await upload(f ? f.name : "", f || null, /^https?:\/\//.test(note) ? "" : note, /^https?:\/\//.test(note) ? note : "");
    $("p-share-msg").textContent = "In Atlas's folder: " + r.saved.join(", "); $("p-file").value = ""; $("p-note").value = "";
  } catch (e) { $("p-share-msg").textContent = e.message; }
}
async function sharedFromOtherApps() {  // things shared with Atlas from the phone's share sheet (idea 44)
  if (!location.search.includes("shared=1") || !("caches" in window)) return;
  history.replaceState(null, "", "/");
  const box = await caches.open("atlas-share");
  const metaR = await box.match("/shared/meta");
  if (!metaR) return;
  const meta = await metaR.json();
  try {
    for (const f of meta.files) { const r = await box.match(f.key); if (r) await upload(f.name, await r.blob()); }
    if (meta.text || meta.url || meta.title) await upload("", null, [meta.title, meta.text].filter(Boolean).join("\n"), meta.url);
    say("atlas", "Got it: what you shared is in Atlas's folder under From phone.");
  } catch (e) { say("atlas", "Sharing did not finish: " + e.message, "warn"); }
  for (const k of await box.keys()) await box.delete(k);
}

async function screen() {
  try { const b = await api("/api/screen"); $("p-screen-img").src = URL.createObjectURL(b); }
  catch (e) { say("atlas", e.message, "warn"); }
}

// ------------------------------------------------------------------ pairing (idea 48)
async function pair() {
  $("p-pair-msg").textContent = "";
  try {
    const r = await fetch("/pair", { method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ code: $("p-code").value.trim(), name: $("p-name").value.trim() || "My phone", kind: "phone" }) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || "Pairing did not work.");
    localStorage.setItem(KEY, j.token);
    history.replaceState(null, "", "/");
    show();
  } catch (e) { $("p-pair-msg").textContent = e.message; }
}

async function show() {
  const paired = !!localStorage.getItem(KEY);
  $("p-pair").hidden = paired; $("p-app").hidden = !paired;
  if (!paired) {
    const m = location.hash.match(/pair=(\d{6})/);
    if (m) $("p-code").value = m[1];
    return;
  }
  try {
    me = await api("/api/me");
    $("p-me").textContent = me.name;
    $("p-screen-card").hidden = !me.can_view_screen;
    setQueue(queue());
    files(); approvals(); flush(); sharedFromOtherApps();
  } catch (e) { $("p-status").textContent = navigator.onLine ? e.message : "Offline: messages wait until you are back."; }
}

$("p-pair-go").addEventListener("click", pair);
$("p-send").addEventListener("click", send);
$("p-text").addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
$("p-share").addEventListener("click", shareNow);
$("p-screen").addEventListener("click", screen);
$("p-forget").addEventListener("click", () => { if (confirm("Forget this phone? You can pair it again with a new code.")) { localStorage.removeItem(KEY); show(); } });
for (const b of document.querySelectorAll("#p-remote button")) {
  b.addEventListener("click", async () => {
    try { const r = await api("/api/control", { method: "POST", body: { action: b.dataset.act } }); $("p-status").textContent = r.ok ? "" : r.note; }
    catch (e) { $("p-status").textContent = e.message; }
  });
}
setInterval(approvals, 3000);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
show();
