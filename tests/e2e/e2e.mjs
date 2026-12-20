// The end-to-end robot: drives the real Atlas window like a person, N rounds. Each round starts a fresh Atlas, uses
// every feature, and ends with the "Turn off Atlas" button, checking that Atlas really exits.
//   node tests/e2e/e2e.mjs ROUNDS [msedge]
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { createRequire } from "node:module";
import { auditPage } from "./a11y_audit.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const ROUNDS = Number(process.argv[2] || 1);
const CHANNEL = process.argv[3] || undefined;
const PORT = Number(process.env.ATLAS_E2E_PORT || 8765);
const URL = `http://127.0.0.1:${PORT}`;
const PY = process.env.ATLAS_PYTHON || "python";
const data = mkdtempSync(join(tmpdir(), "atlas-e2e-"));
const FEATURES = ["start", "welcome/key", "first-time tour", "home dashboard", "second brain key", "council", "double-check",
  "reminder", "debate", "watch", "simulation mode", "mission", "workflow", "knowledge vault", "knowledge links", "capabilities page", "self-test", "proposals", "chat", "permission allow", "permission deny", "calculator", "memory", "file write (asks)", "file read", "new conversation",
  "mcp import", "mcp doctor", "mcp probe", "mcp on/off", "openclaw preset form", "talk style", "jarvis preset",
  "names", "email settings", "calendar", "camera", "voice consent", "push to talk and mini mode", "barge-in and call mode", "writing room", "spoken reply", "read aloud saved", "activity log", "formatted answers", "command palette and theme", "caribbean voices with consent", "accessibility", "stop everything", "undo", "erase my data", "turn off"];
const passed = Object.fromEntries(FEATURES.map((f) => [f, 0]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function health() {
  try { const r = await fetch(`${URL}/api/health`); return r.ok && (await r.json()).app === "atlas"; } catch { return false; }
}

function startAtlas() {
  const p = spawn(PY, [resolve("tests/e2e/serve.py"), String(PORT)], {
    env: { ...process.env, ATLAS_DATA_DIR: data, ATLAS_WORKSPACE: join(data, "workspace"), ATLAS_NO_WINDOW: "1" }, stdio: ["ignore", "pipe", "pipe"] });
  p.log = "";
  p.stdout.on("data", (d) => (p.log += d)); p.stderr.on("data", (d) => (p.log += d));
  p.exited = new Promise((r) => p.on("exit", (code) => r(code)));
  return p;
}

// A fake camera (a moving test pattern) so the camera button can be tested on machines without one.
// and a fake microphone: a pause, then something voice-like (a varying, pulsing tone), over and over
function fakeVoiceWav(path) {
  const rate = 16000, quiet = 0.8, loud = 2.5, n = Math.round(rate * (quiet + loud));
  const buf = Buffer.alloc(44 + n * 2);
  buf.write("RIFF", 0); buf.writeUInt32LE(36 + n * 2, 4); buf.write("WAVEfmt ", 8); buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); buf.writeUInt16LE(1, 22); buf.writeUInt32LE(rate, 24); buf.writeUInt32LE(rate * 2, 28);
  buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write("data", 36); buf.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    let x = 0;
    if (t > quiet) {
      const f = 140 + 40 * Math.sin(2 * Math.PI * 1.3 * t), env = 0.55 + 0.45 * Math.sin(2 * Math.PI * 4 * t);
      for (let h = 1; h <= 5; h++) x += Math.sin(2 * Math.PI * f * h * t) / h;
      x *= 0.35 * env;
    }
    buf.writeInt16LE(Math.max(-32767, Math.min(32767, Math.round(x * 32767))), 44 + i * 2);
  }
  writeFileSync(path, buf);
  return path;
}
const voiceWav = fakeVoiceWav(join(tmpdir(), `atlas-fake-voice-${process.pid}.wav`));
const browser = await chromium.launch({ ...(CHANNEL ? { channel: CHANNEL } : {}), headless: !process.env.ATLAS_E2E_HEADED,
  args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", `--use-file-for-fake-audio-capture=${voiceWav}`] });
const config = JSON.stringify({ mcp: { servers: {
  local: { command: process.env.ATLAS_PYTHON_ABS || PY, args: ["-I", join(data, "mcp_fake_server.py")], toolFilter: { exclude: ["env"] } },
  docs: { url: "https://mcp.example.com/mcp", transport: "streamable-http", enabled: true, connectionTimeoutMs: 5000,
          requestTimeoutMs: 20000, toolFilter: { include: ["search", "read_*"] } } } } }, null, 2);

let failure = null;
for (let round = 1; round <= ROUNDS && !failure; round++) {
  const atlas = startAtlas();
  const page = await browser.newPage();
  // Record what Atlas hands to the browser's speech, and whether a real voice started and finished it
  await page.addInitScript(() => {
    // a stand-in for speech recognition when the robot asks for it (?fakemic=1): hears "push to talk works"
    if (new URLSearchParams(location.search).get("fakemic") === "1") {
      window.__mic = { started: 0, stopped: 0 };
      class FakeRec {
        start() { window.__mic.started++; }
        stop() {
          window.__mic.stopped++;
          const said = window.__say || "push to talk works";
          setTimeout(() => { this.onresult && this.onresult({ results: [[{ transcript: said }]] }); this.onend && this.onend(); }, 10);
        }
      }
      window.SpeechRecognition = FakeRec;
      window.webkitSpeechRecognition = FakeRec;
    }
    window.__spoken = [];
    if (!("speechSynthesis" in window)) return;
    const real = speechSynthesis.speak.bind(speechSynthesis);
    speechSynthesis.speak = (u) => {
      const rec = { text: u.text, voice: "", started: false, ended: false, error: "" };
      window.__spoken.push(rec);
      u.addEventListener("start", () => { rec.started = true; rec.voice = u.voice ? u.voice.name : "(default voice)"; });
      u.addEventListener("end", () => { rec.ended = true; });
      u.addEventListener("error", (e) => { rec.error = e.error || "error"; });
      real(u);
    };
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  let dialogs = [];
  let answer = true;
  page.on("dialog", async (d) => { dialogs.push(d.message()); answer ? await d.accept(d.type() === "prompt" ? d.defaultValue() : undefined) : await d.dismiss(); });
  const step = async (name, fn) => {
    try { await fn(); passed[name]++; }
    catch (e) {
      const msg = /did not start|printed an error/.test(e.message) ? e.message : e.message.split("\n")[0];
      throw new Error(`round ${round}, ${name}: ${msg}`);
    }
  };
  const PAGES = { Home: "home", Chat: "chat", Missions: "missions", "MCP servers": "mcp", Memory: "memory",
                  Capabilities: "capabilities", Activity: "activity", Settings: "settings", Voices: "voices" };
  const tab = (t) => page.locator(`.tab[data-page=${PAGES[t]}]`).click();
  const say = async (text) => { await page.fill("#input", text); await page.press("#input", "Enter"); };
  const lastAnswer = () => page.locator(".msg.assistant:not(.thinking)").last();
  try {
    await step("start", async () => {
      for (let i = 0; i < 120 && !(await health()); i++) await sleep(250);
      if (!(await health())) throw new Error("Atlas did not start:\n" + atlas.log.slice(-3000));
      await page.goto(URL);
      await page.locator("#brand-status").filter({ hasText: /Online|Needs an AI key/ }).waitFor();
    });
    await step("welcome/key", async () => {
      if (round === 1) {
        await page.locator("#setup").waitFor();
        await page.selectOption("#setup-provider", "groq");
        await page.fill("#setup-key", "gsk_" + "e".repeat(40));
        await page.click("#setup-save");
      }
      await page.locator("#setup").waitFor({ state: "hidden" });
      await page.locator("#brand-status", { hasText: "Online" }).waitFor();
    });
    await step("first-time tour", async () => {
      await page.locator("#tour").waitFor();
      if (!/1 of 7/.test(await page.locator("#tour-count").textContent())) throw new Error("the tour did not start at its first stop");
      for (let i = 0; i < 3; i++) await page.click("#tour-next");
      if ((await page.locator("#tour-title").textContent()) !== "Missions") throw new Error("the tour lost its place");
      if (!(await page.locator('.tab[data-page="missions"]').getAttribute("class")).includes("tour-spot")) throw new Error("the tour did not point at the tab");
      await page.click("#tour-back");
      if ((await page.locator("#tour-title").textContent()) !== "Chat") throw new Error("Back did not go back");
      if (round % 2) await page.click("#tour-skip");
      else { for (let i = 0; i < 5; i++) await page.click("#tour-next"); }  // from Chat (2 of 7) to Done
      await page.locator("#tour").waitFor({ state: "hidden" });
      if (await page.locator(".tour-spot").count()) throw new Error("the tour left a highlight behind");
      await page.reload();
      await page.locator("#brand-status", { hasText: "Online" }).waitFor();
      await sleep(300);
      if (await page.locator("#tour").isVisible()) throw new Error("the tour came back after it was finished");
    });
    await step("home dashboard", async () => {
      await tab("Home");
      await page.locator("#greeting").filter({ hasText: /Good (morning|afternoon|evening|night)/ }).waitFor();
      await page.waitForFunction(() => document.querySelectorAll("#sys-bars .bar").length === 3);
      await page.locator("#home-brains tr", { hasText: "Groq" }).locator(".pill.ready").waitFor();
      await page.click("#home-diagnose");
      await page.locator("#sys-diag li", { hasText: "Disk space" }).waitFor();
      // getting started: what is done is ticked; today so far
      const start = page.locator("#start-items li");
      if (round === 1) {
        await page.locator("#start-items li", { hasText: "✓ Add an AI brain" }).waitFor();
        await page.locator("#start-items li", { hasText: "✓ Take the quick tour" }).waitFor();
      }
      if (await start.count() && !(await page.locator("#start-items").textContent()).includes("Add an AI brain")) throw new Error("the checklist is wrong");
    });
    await step("second brain key", async () => {
      if (round === 1) {
        await tab("Settings");
        await page.selectOption("#s-key-provider", "anthropic");
        await page.fill("#s-key", "sk-ant-" + "e".repeat(40));
        await page.click("#s-key-save");
        await page.locator("#s-keys tr", { hasText: "Claude" }).locator(".ok").waitFor();
      }
      await tab("Home");
      await page.locator("#home-brains tr", { hasText: "Claude" }).locator(".pill.ready").waitFor();
    });
    await step("mcp import", async () => {
      await tab("MCP servers");
      await page.fill("#mcp-paste", config);
      await page.click("#mcp-import");
      await page.locator("#mcp-msg", { hasText: /Added: (local, docs|docs, local)/ }).waitFor();
      await page.locator(".server", { hasText: "Only: search, read_*" }).waitFor();
    });
    await step("mcp doctor", async () => {
      const docs = page.locator(".server").filter({ has: page.locator("strong", { hasText: /^docs$/ }) });
      await docs.getByRole("button", { name: "Doctor" }).click();
      await docs.locator(".checks", { hasText: "tool filter: only search, read_*" }).waitFor();
    });
    await step("mcp probe", async () => {
      dialogs = []; answer = true;
      const local = page.locator(".server").filter({ has: page.locator("strong", { hasText: /^local$/ }) });
      await local.getByRole("button", { name: "Probe" }).click();
      await local.locator(".checks", { hasText: "tools: 2 of 2 offered to Atlas" }).waitFor({ timeout: 30000 });
      if (!dialogs.some((d) => d.includes("starts its program"))) throw new Error("no warning before starting the program");
    });
    await step("mcp on/off", async () => {
      const docs = () => page.locator(".server").filter({ has: page.locator("strong", { hasText: /^docs$/ }) });
      await docs().getByRole("button", { name: "Turn off" }).click();
      await docs().locator(".warn", { hasText: "off" }).waitFor();
      await docs().getByRole("button", { name: "Turn on" }).click();
      await docs().locator(".ok", { hasText: "on" }).waitFor();
    });
    await step("openclaw preset form", async () => {
      await page.getByRole("button", { name: "+ OpenClaw", exact: true }).click();
      const token = page.locator("#preset-form input[type=password]");
      await token.waitFor();
      await page.locator("#preset-form").getByRole("button", { name: "Cancel" }).click();
      await page.locator("#preset-form").waitFor({ state: "hidden" });
      // OpenClaw's own command (openclaw mcp serve): nothing to fill in, it explains what it needs
      await page.getByRole("button", { name: "+ OpenClaw (its own command)", exact: true }).click();
      await page.locator("#preset-form", { hasText: "openclaw mcp serve" }).waitFor();
      if (await page.locator("#preset-form input").count()) throw new Error("the command preset should ask nothing");
      await page.locator("#preset-form").getByRole("button", { name: "Cancel" }).click();
      await page.locator("#preset-form").waitFor({ state: "hidden" });
    });
    await step("chat", async () => {
      await tab("Chat");
      await say(`hello ${round}`);
      await lastAnswer().filter({ hasText: `You said: hello ${round}` }).waitFor();
      const [r] = await Promise.all([page.waitForResponse((x) => x.url().endsWith("/api/feedback") && x.request().method() === "POST"),
        lastAnswer().getByRole("button", { name: "Good answer" }).click()]);
      if (!r.ok() || (await r.json()).good < 1) throw new Error("the thumbs up was not kept");
    });
    await step("permission allow", async () => {
      await say(`use echo allow-${round}`);
      const card = page.locator("#pending-inline .approval");
      await card.waitFor();
      if (!(await card.textContent()).includes('"echo" on the MCP server "local"')) throw new Error("card does not say what will run");
      await page.locator("#badge", { hasText: "1" }).waitFor();
      await card.getByRole("button", { name: "Allow once" }).click();
      await lastAnswer().filter({ hasText: `The tool said: echo allow-${round}` }).waitFor({ timeout: 30000 });
    });
    await step("permission deny", async () => {
      await say(`use echo deny-${round}`);
      const card = page.locator("#pending-inline .approval");
      await card.waitFor();
      await card.getByRole("button", { name: "Don't allow" }).click();
      await lastAnswer().filter({ hasText: "did not allow" }).waitFor({ timeout: 30000 });
      if ((await page.locator(".msg.assistant").last().textContent()).includes("echo deny")) throw new Error("denied tool ran");
    });
    await step("calculator", async () => {
      await say(`calc ${round} * 3 + 0.5`);
      await lastAnswer().filter({ hasText: `= ${round * 3 + 0.5}` }).waitFor();
      if (await page.locator("#pending-inline .approval").count()) throw new Error("the calculator asked for permission");
    });
    await step("memory", async () => {
      await say(`remember favourite number is ${round}`);
      await lastAnswer().filter({ hasText: "Remembered" }).waitFor();
      await tab("Memory");
      const row = page.locator("#s-memory tr", { hasText: `favourite number is ${round}` });
      await row.waitFor();
      await row.getByRole("button", { name: "Forget" }).click();
      await row.waitFor({ state: "detached" });
      await tab("Chat");
    });
    await step("file write (asks)", async () => {
      await say(`save file notes/round-${round}.txt hello-from-round-${round}`);
      const card = page.locator("#pending-inline .approval");
      await card.waitFor();
      if (!(await card.textContent()).includes(`notes/round-${round}.txt`)) throw new Error("card does not name the file");
      await card.getByRole("button", { name: "Allow once" }).click();
      await lastAnswer().filter({ hasText: `Saved notes` }).waitFor();
      // a guess at the next step: a button under the answer, never done by itself
      await page.locator(".next-steps button", { hasText: "Read that file back to me" }).last().waitFor();
    });
    await step("file read", async () => {
      await say(`read file notes/round-${round}.txt`);
      await lastAnswer().filter({ hasText: `hello-from-round-${round}` }).waitFor();
      if (await page.locator("#pending-inline .approval").count()) throw new Error("reading asked for permission");
    });
    await step("council", async () => {
      await tab("Chat");
      await page.check("#council");
      await say(`council question ${round}`);
      const a = lastAnswer().filter({ hasText: "Council: all members agreed" });
      await a.waitFor();
      if (!(await a.textContent()).includes("judged by")) throw new Error("the answer does not say who judged");
      await page.uncheck("#council");
    });
    await step("double-check", async () => {
      await tab("Settings");
      await page.check("#s-verify");
      await page.locator("#s-msg", { hasText: "Saved" }).waitFor();
      await tab("Chat");
      await say(`check ${round}`);
      await lastAnswer().filter({ hasText: "double-checked" }).waitFor();
      await tab("Settings");
      await page.uncheck("#s-verify");
      await page.locator("#s-msg", { hasText: "Saved" }).waitFor();
      await tab("Chat");
    });
    await step("reminder", async () => {
      await say(`remind me stretch-${round} in 2 hours`);
      await lastAnswer().filter({ hasText: "Reminder set" }).waitFor();
      await tab("Memory");
      const row = page.locator("#reminder-list tr", { hasText: `stretch-${round}` });
      await row.waitFor();
      await row.getByRole("button", { name: "Done" }).click();
      await row.waitFor({ state: "detached" });
      await tab("Chat");
    });
    await step("debate", async () => {
      await page.check("#debate");
      await say(`debate question ${round}`);
      const a = lastAnswer().filter({ hasText: "Council: all members agreed" });
      await a.waitFor();
      if (!(await a.textContent()).includes("Debate:")) throw new Error("the answer does not show the debate");
      await page.uncheck("#debate");
    });
    await step("watch", async () => {
      await say(`watch file notes/round-${round}.txt`);
      await lastAnswer().filter({ hasText: "Watching notes/round-" }).waitFor();
      await tab("Memory");
      const row = page.locator("#watch-list tr", { hasText: `notes/round-${round}.txt` });
      await row.waitFor();
      await row.getByRole("button", { name: "Stop" }).click();
      await row.waitFor({ state: "detached" });
      await tab("Chat");
    });
    await step("simulation mode", async () => {
      await tab("Settings");
      await page.check("#s-simulate");
      await page.locator("#s-msg", { hasText: "Simulation mode on" }).waitFor();
      await tab("Chat");
      await say(`save file sim/round-${round}.txt should-not-exist`);
      await lastAnswer().filter({ hasText: "SIMULATION (nothing was done)" }).waitFor();
      if (await page.locator("#pending-inline .approval").count()) throw new Error("simulation asked for permission");
      await tab("Settings");
      await page.uncheck("#s-simulate");
      await page.locator("#s-msg", { hasText: "Simulation mode off" }).waitFor();
      await tab("Chat");
    });
    await step("new conversation", async () => {
      await page.click("#new-chat");
      await page.waitForFunction(() => document.querySelectorAll("#messages .msg").length === 0);
    });
    await step("talk style", async () => {
      await tab("Settings");
      await page.locator("#s-styles button", { hasText: "Ultra terse" }).click();
      await page.locator("#s-styles button.on", { hasText: "Ultra terse" }).waitFor();
      await tab("Chat"); await say("style check");
      await lastAnswer().filter({ hasText: "(ultra)" }).waitFor();
      await tab("Settings");
      await page.locator("#s-styles button", { hasText: "Normal" }).click();
      await page.locator("#s-styles button.on", { hasText: "Normal" }).waitFor();
    });
    await step("jarvis preset", async () => {
      await page.click("#s-jarvis");
      await page.locator("#brand-name", { hasText: "JARVIS" }).waitFor();
      await tab("Chat"); await say("who are you");
      await lastAnswer().filter({ hasText: "I am JARVIS" }).waitFor();
    });
    await step("names", async () => {
      await tab("Settings");
      await page.fill("#s-name", "Atlas"); await page.fill("#s-callme", "");
      await page.click("#s-names-save");
      await page.locator("#brand-name", { hasText: /^Atlas$/ }).waitFor();
    });
    await step("email settings", async () => {
      await tab("Settings");
      const secret = `robot-pass-${round}-${Date.now()}`;
      await page.fill("#m-host", "127.0.0.1"); await page.fill("#m-port", "2525");
      await page.selectOption("#m-security", "none");
      await page.fill("#m-from", "robot@example.org"); await page.fill("#m-user", "robot"); await page.fill("#m-pass", secret);
      await page.click("#m-save");
      await page.locator("#m-msg.ok", { hasText: "stored protected" }).waitFor();
      if (await page.inputValue("#m-pass")) throw new Error("the password stayed in the box");
      const pub = await page.evaluate(async () => JSON.stringify(await (await fetch("/api/settings")).json()));
      if (pub.includes(secret)) throw new Error("the window was sent the mail password");
      if (!JSON.parse(pub).mail_password_set) throw new Error("the password was not saved");
    });
    await step("calendar", async () => {
      await tab("Memory");
      const title = `Robot meeting ${round}`;
      await page.fill("#event-title", title); await page.fill("#event-when", "tomorrow at 9:00");
      await page.click("#event-form button[type=submit]");
      const row = page.locator("#event-list tr", { hasText: title });
      await row.waitFor();
      await row.getByRole("button", { name: "Remove" }).click();
      await row.waitFor({ state: "detached" });
      const before = errors.length;  // the browser logs the refused request; that one is expected
      await page.fill("#event-title", "Bad date"); await page.fill("#event-when", "whenever");
      await page.click("#event-form button[type=submit]");
      await page.locator("#event-msg.fail").waitFor();
      const added = errors.splice(before);
      const other = added.filter((x) => !x.includes("status of 400"));
      if (other.length || added.length > 1) throw new Error(`unexpected errors: ${added.join(" | ")}`);
    });
    await step("camera", async () => {
      await tab("Chat");
      const looks = [];
      const onReq = (r) => { if (r.url().endsWith("/api/camera/look")) looks.push(r); };
      page.on("request", onReq);
      // watch the camera itself, to prove it is switched off after the picture
      await page.evaluate(() => {
        const orig = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
        window.__streams = [];
        navigator.mediaDevices.getUserMedia = async (c) => { const s = await orig(c); window.__streams.push(s); return s; };
      });
      dialogs = []; answer = false;  // say no: the camera must not turn on and nothing is sent
      await page.click("#camera");
      await sleep(800);
      if (!dialogs.length || !/camera/i.test(dialogs[0])) throw new Error("no consent question before the camera");
      if (looks.length || await page.evaluate(() => window.__streams.length)) throw new Error("the camera was used after 'no'");
      answer = true;
      await page.fill("#input", `What colour is this, round ${round}?`);
      await page.click("#camera");
      const reply = page.locator(".msg.assistant", { hasText: "average colour" }).last();
      await reply.waitFor({ timeout: 20000 });
      if (!/\d+x\d+ pixels/.test(await reply.textContent())) throw new Error("the AI did not get the real picture");
      await page.locator(".msg.user img.snap").last().waitFor();
      const live = await page.evaluate(() => window.__streams.flatMap((s) => s.getTracks()).filter((t) => t.readyState !== "ended").length);
      if (live) throw new Error("the camera was left on");
      if (looks.length !== 1) throw new Error(`expected one picture sent, saw ${looks.length}`);
      page.off("request", onReq);
      const act = await page.evaluate(async () => JSON.stringify(await (await fetch("/api/activity")).json()));
      if (!act.includes("camera.look")) throw new Error("the picture is not in the activity log");
    });
    await step("voice consent", async () => {
      await tab("Chat");
      dialogs = []; answer = false;  // read the warning, then say no: nothing is recorded
      await page.click("#mic");
      for (let i = 0; i < 40 && !dialogs.length; i++) await sleep(50);
      answer = true;
      if (!dialogs.some((d) => d.includes("online speech service"))) throw new Error("no privacy notice before speech input");
      if (await page.locator("#mic.listening").count()) throw new Error("listening although the user said no");
    });
    await step("push to talk and mini mode", async () => {
      await page.goto(URL + "/?fakemic=1");
      await page.locator("#brand-status", { hasText: "Online" }).waitFor();
      if (await page.locator("#tour").isVisible()) await page.click("#tour-skip");
      await page.evaluate(() => { localStorage.setItem("atlas.voice.consent", "1"); localStorage.setItem("atlas.ack", "1"); window.__spoken = []; });
      await page.keyboard.down("Control");
      await page.keyboard.down("Space");
      await page.locator("#mic.listening").waitFor();
      await page.locator("#orb.listening").waitFor();  // the orb shows Atlas is listening
      await page.keyboard.up("Space");
      await page.keyboard.up("Control");
      await page.locator(".msg.user", { hasText: "push to talk works" }).last().waitFor();
      await lastAnswer().filter({ hasText: "You said: push to talk works" }).waitFor();
      if (!(await page.evaluate(() => window.__spoken.some((x) => x.text === "On it.")))) throw new Error("no acknowledgement was spoken");
      await page.locator("#orb.idle").waitFor();
      await page.evaluate(() => localStorage.setItem("atlas.ack", ""));
      if (await page.locator("#mic.listening").count()) throw new Error("still listening after the keys were let go");
      // long answers are spoken sentence by sentence (they start at once, and browsers do not cut them off)
      await page.evaluate(() => { window.__spoken = []; speak("First sentence here. " + "This is a longer middle part of the answer that goes on. ".repeat(8) + "Last one."); });
      await page.waitForFunction(() => window.__spoken.length >= 3);
      if (!(await page.evaluate(() => window.__spoken[0].text.startsWith("First sentence here.") && window.__spoken.at(-1).text.endsWith("Last one."))))
        throw new Error("the chunks are not in order");
      await page.evaluate(() => stopSpeaking());
      // a spoken "no" refuses a waiting request; a spoken "yes" allows only a lookup, never a change
      const holdAndSay = async (words) => {
        await page.evaluate((w) => { window.__say = w; }, words);
        await page.keyboard.down("Control"); await page.keyboard.down("Space");
        await page.locator("#mic.listening").waitFor();
        await page.keyboard.up("Space"); await page.keyboard.up("Control");
      };
      await say(`save file notes/voice-${round}.txt by-voice`);
      await page.locator("#pending-inline .approval").waitFor();
      await holdAndSay("yes");
      await page.locator(".toast", { hasText: "Saying yes works only for lookups" }).last().waitFor();
      if (!(await page.locator("#pending-inline .approval").count())) throw new Error("a spoken yes allowed a file change");
      await holdAndSay("no");
      await lastAnswer().filter({ hasText: "did not allow" }).waitFor();
      await say(`define serendipity`);
      await page.locator("#pending-inline .approval").waitFor();
      await holdAndSay("yes");
      await page.locator("#pending-inline .approval").waitFor({ state: "detached" });
      await lastAnswer().filter({ hasText: "The tool answered" }).waitFor({ timeout: 60000 });
      await page.evaluate(() => { window.__say = ""; });
      // mini mode, from the command palette
      await page.keyboard.press("Control+k");
      await page.fill("#palette-input", "mini mode");
      await page.keyboard.press("Enter");
      await page.locator("body.mini").waitFor();
      if (await page.locator("nav").isVisible()) throw new Error("the side bar shows in mini mode");
      await page.reload();
      await page.locator("body.mini").waitFor();  // it stays mini until you leave it
      await page.click("#mini-exit");
      await page.locator("nav").waitFor();
      await page.goto(URL);
      await page.locator("#brand-status", { hasText: "Online" }).waitFor();
    });
    await step("barge-in and call mode", async () => {
      // hands-free with a fake microphone: talking over Atlas stops it and it listens; what you say goes to Atlas,
      // it answers, and it listens again (one full turn of call mode)
      await page.goto(URL + "/?fakemic=1");
      await tab("Chat");
      await page.evaluate(() => { localStorage.setItem("atlas.voice.consent", "1"); });
      await page.check("#handsfree");
      await page.uncheck("#speak");
      await page.evaluate(() => { window.__bargedIn = 0; window.__mic.started = 0; setOrb("speaking"); });
      await page.waitForFunction(() => window.__bargedIn >= 1 && window.__mic.started >= 1, null, { timeout: 20000 });
      await page.evaluate(() => { window.__say = `call mode works`; rec.stop(); });
      await tab("Chat");  // the page may have opened on Home after loading
      await lastAnswer().filter({ hasText: "You said: call mode works" }).waitFor();
      await page.waitForFunction(() => window.__mic.started >= 2, null, { timeout: 15000 });  // listening again
      await page.evaluate(() => { if (rec) { rec.onresult = null; rec.stop(); } window.__say = ""; });
      await page.uncheck("#handsfree");
      if (await page.evaluate(() => barge.stream !== null)) throw new Error("the microphone was not let go");
    });

    await step("writing room", async () => {
      await page.locator('.tab[data-page="write"]').click();
      await page.fill("#w-new", `Story ${round}`);
      await page.click("#w-create");
      await page.locator("#w-pieces", { hasText: `Story ${round}` }).waitFor();
      await page.fill("#w-text", `The rain came down on Port of Spain in round ${round}, and Ana ran for the market.`);
      await page.locator("#w-saved", { hasText: "Saved." }).waitFor();
      if (!(await page.locator("#w-count").textContent()).startsWith("17 words")) throw new Error("the word count is wrong");
      await page.reload();
      await page.locator("#brand-status", { hasText: "Online" }).waitFor();
      await page.locator('.tab[data-page="write"]').click();
      await page.selectOption("#w-pieces", `Story ${round}`);
      await page.waitForFunction((r) => document.querySelector("#w-text").value.includes(`round ${r}`), round);
      await page.click("#w-continue");
      await page.locator("#w-accept").waitFor({ state: "visible" });
      await page.click("#w-accept");
      await page.waitForFunction(() => document.querySelector("#w-text").value.split("\n\n").length >= 2);
      await page.locator("#w-saved", { hasText: "Saved." }).waitFor();
    });
    await step("spoken reply", async () => {
      await tab("Chat");
      await page.check("#speak");
      await page.evaluate(() => { window.__spoken = []; });
      await say(`speak ${round}`);
      await lastAnswer().filter({ hasText: `You said: speak ${round}` }).waitFor();
      await page.waitForFunction((r) => window.__spoken.some((x) => x.text.includes(`You said: speak ${r}`)), round);
      if (CHANNEL === "msedge") {  // Edge on Windows has real voices: the reply must really be spoken, start to end
        const voices = await page.evaluate(() => speechSynthesis.getVoices().map((v) => v.name));
        if (!voices.length) throw new Error("Edge has no voices on this computer");
        const heard = await page.waitForFunction((r) => window.__spoken.some((x) => x.text.includes(`You said: speak ${r}`)
          && ((x.started && x.ended) || x.error)), round, { timeout: 20000 }).then(() => true, () => false);
        const rec = await page.evaluate((r) => window.__spoken.find((x) => x.text.includes(`You said: speak ${r}`)), round);
        // No sound device (the build machines have none): the voice never starts, or fails to synthesise. That is the
        // machine, not Atlas, so it is reported, not failed. Any other error is Atlas's to fix.
        const noAudio = !heard || ["synthesis-failed", "audio-busy", "audio-hardware"].includes(rec.error);
        if (rec.error && !noAudio) throw new Error(`the voice could not speak (${rec.error}); voices: ${voices.slice(0, 3).join(", ")}`);
        console.log(!noAudio ? `round ${round}: spoken reply "${rec.text}" was spoken start to end in ${rec.voice}`
          : `round ${round}: spoken reply NOT VERIFIED: handed to speech, ${voices.length} voices (${voices[0]}), but this `
            + `machine could not play it (${rec.error || "the voice never started"}; it has no sound device)`);
      }
      await page.uncheck("#speak");
      await sleep(300);
    });
    await step("read aloud saved", async () => {
      await page.check("#speak");
      await sleep(300);
      await page.reload();
      await page.locator("#brand-status", { hasText: "Online" }).waitFor();
      await page.waitForFunction(() => document.getElementById("speak").checked);
      await tab("Chat");
      await page.uncheck("#speak");
      await sleep(300);
    });
    await step("mission", async () => {
      await tab("Missions");
      await page.fill("#mission-objective", `mission fact ${round}`);
      await page.locator("#mission-form button[type=submit]").click();
      await page.locator("#mission-detail", { hasText: "Verified complete" }).waitFor({ timeout: 30000 });
      await page.locator("#mission-detail .report", { hasText: "Evidence (tools that ran): memory_save" }).waitFor();
      await tab("Memory");
      await page.locator("#s-memory tr", { hasText: `mission fact ${round}` }).waitFor();
      const row = page.locator("#s-memory tr", { hasText: `mission fact ${round}` });
      await row.getByRole("button", { name: "Forget" }).click();
      await row.waitFor({ state: "detached" });
    });
    await step("workflow", async () => {
      await tab("Missions");
      answer = true;
      await page.locator("#mission-detail").getByRole("button", { name: "Save as workflow" }).click();
      await page.locator(".toast", { hasText: "saved" }).first().waitFor();
      await tab("Memory");
      const row = page.locator("#workflow-list tr", { hasText: `mission fact ${round}` }).first();
      await row.waitFor();
      await row.getByRole("button", { name: "Run" }).click();
      await page.locator("#mission-detail", { hasText: "Verified complete" }).waitFor({ timeout: 30000 });
      await tab("Memory");
      await page.locator("#workflow-list tr", { hasText: `mission fact ${round}` }).first().getByRole("button", { name: "Remove" }).click();
      await page.locator("#workflow-list tr", { hasText: `mission fact ${round}` }).waitFor({ state: "detached" });
    });
    await step("knowledge vault", async () => {
      await page.fill("#vault-q", `mission fact ${round}`);
      await page.locator("#vault-form button[type=submit]").click();
      await page.locator("#vault-results tr", { hasText: "mission" }).first().waitFor();
    });
    await step("knowledge links", async () => {
      writeFileSync(join(data, "contacts.json"), JSON.stringify([
        { id: `c${round}a`, name: "Sam", phone: "", email: "", note: "neighbour, knows Priya" },
        { id: `c${round}b`, name: "Priya", phone: "", email: "", note: "" }]));
      writeFileSync(join(data, "decisions.json"), JSON.stringify([
        { id: `d${round}`, decision: "Sam builds the raised beds", reason: "", project: "Garden", at: Date.now() / 1000 }]));
      await tab("Chat"); await tab("Memory");
      await page.locator("#link-list tr", { hasText: "Priya ↔ Sam" }).waitFor();
      await page.locator("#link-list tr", { hasText: "Garden ↔ Sam" }).waitFor();
    });
    await step("capabilities page", async () => {
      await tab("Capabilities");
      await page.locator("#cap-summary .tag.real").waitFor();
      if ((await page.locator("#cap-list .card").count()) < 8) throw new Error("capability groups missing");
    });
    await step("self-test", async () => {
      await page.click("#selftest-run");
      await page.locator("#selftest-results li.ok", { hasText: "9 of 9 checks passed" }).waitFor({ timeout: 30000 });
      await page.locator("#tool-record tr", { hasText: "memory_save" }).waitFor();
    });
    await step("proposals", async () => {
      await page.locator("#proposal-list li").first().waitFor();
      const props = await page.evaluate(async () => (await fetch("/api/proposals")).json());
      const shown = await page.locator("#proposal-list li").count();
      if (props.length ? shown !== props.length : shown !== 1) throw new Error(`proposals: ${props.length} from the API, ${shown} shown`);
      if (props.some((p) => !p.title || !p.evidence)) throw new Error("a proposal without evidence");
    });
    await step("activity log", async () => {
      await tab("Activity");
      await page.locator("#activity tr", { hasText: "approval.allowed" }).first().waitFor();
      await page.locator("#activity tr", { hasText: "approval.denied" }).first().waitFor();
      await page.selectOption("#activity-filter", "tools");  // the developer view: each call and its result
      await page.locator("#activity tr", { hasText: "tool.done" }).first().waitFor();
      await page.locator("#activity tr", { hasText: "approval.allowed" }).first().waitFor({ state: "detached", timeout: 10000 })
        .catch(() => { throw new Error("the tools filter let other rows through"); });
      await page.fill("#activity-search", "calculate");
      await page.locator("#activity tr", { hasText: "calculate" }).first().waitFor();
      await page.fill("#activity-search", "");
      await page.selectOption("#activity-filter", "all");
    });
    await step("formatted answers", async () => {
      const r = await page.evaluate(() => {
        const d = document.createElement("div");
        d.append(formatted("# Title\n- one **bold**\n- two `code`\n1. first\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
          + "See [docs](https://example.org/x) and https://example.org/y. <img src=x onerror=alert(1)> [bad](javascript:alert(1))\n"
          + "```\n<b>raw</b>\n```"));
        return { h: d.querySelectorAll("h3").length, li: d.querySelectorAll("li").length, ol: d.querySelectorAll("ol").length,
          strong: d.querySelectorAll("strong").length, td: d.querySelectorAll("td").length,
          links: [...d.querySelectorAll("a")].map((a) => a.getAttribute("href")),
          live: d.querySelectorAll("img, b, script").length, pre: d.querySelector("pre").textContent, text: d.textContent };
      });
      if (r.h !== 1 || r.li !== 3 || r.ol !== 1 || r.strong !== 1 || r.td !== 2) throw new Error(`not formatted: ${JSON.stringify(r)}`);
      if (JSON.stringify(r.links) !== JSON.stringify(["https://example.org/x", "https://example.org/y"])) throw new Error(`links: ${r.links}`);
      if (r.live !== 0 || r.pre !== "<b>raw</b>" || !r.text.includes("<img src=x onerror=alert(1)>")) throw new Error("HTML from an answer became live");
    });
    await step("command palette and theme", async () => {
      await page.keyboard.press("Control+K");
      await page.locator("#palette").waitFor({ state: "visible" });
      await page.fill("#palette-input", "light or dark");
      await page.keyboard.press("Enter");
      await page.locator("#palette").waitFor({ state: "hidden" });
      const light = await page.evaluate(() => document.documentElement.dataset.theme);
      const bg = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--bg").trim());
      if (light !== "light" || bg !== "#eef3fa") throw new Error(`the theme did not change: ${light} ${bg}`);
      await page.keyboard.press("Control+K");
      await page.fill("#palette-input", "light or dark");
      await page.keyboard.press("Enter");
      if (await page.evaluate(() => document.documentElement.dataset.theme) !== "dark") throw new Error("could not switch back");
      await page.keyboard.press("Control+K");  // anything else is asked of Atlas
      await page.fill("#palette-input", `palette ${round}`);
      await page.keyboard.press("Enter");
      await lastAnswer().filter({ hasText: `You said: palette ${round}` }).waitFor();
      await page.keyboard.press("Control+K");
      await page.fill("#palette-input", "go to activity");
      await page.keyboard.press("Enter");
      await page.locator("#page-activity").waitFor({ state: "visible" });
    });
    await step("caribbean voices with consent", async () => {
      await tab("Voices");
      await page.click("#v-add");
      await page.click("#v-consent-go");  // not agreed yet: refused
      await page.locator("#v-consent-msg", { hasText: "without consent" }).waitFor();
      await page.fill("#v-label", `Robot speaker ${round}`);
      await page.selectOption("#v-variety", "Bajan");
      await page.fill("#v-signature", "Robot Tester");
      await page.check("#v-agree");
      await page.click("#v-consent-go");
      await page.locator("#v-record").waitFor({ state: "visible" });
      await page.click("#v-rec");
      await page.waitForTimeout(1200);
      await page.click("#v-rec");
      await page.locator("#v-save-row").waitFor({ state: "visible" });
      await page.fill("#v-said", "Good morning Atlas");
      await page.click("#v-save");
      await page.locator("#v-speakers li", { hasText: `Robot speaker ${round}` }).filter({ hasText: "1 of 15" }).waitFor();
      await page.locator("#v-speakers li", { hasText: `Robot speaker ${round}` }).locator("button.danger").click();
      await page.locator("#v-speakers li", { hasText: `Robot speaker ${round}` }).waitFor({ state: "detached" });
    });

    await step("accessibility", async () => {
      // every page as a screen reader and a keyboard user meet it: names, labels, focus, reduced motion, landmarks
      const problems = await auditPage(page);
      if (problems.length) throw new Error("accessibility: " + problems.join("; "));
      await page.emulateMedia({ reducedMotion: "reduce" });
      const spin = await page.evaluate(() => getComputedStyle(document.querySelector(".orb")).animationName);
      await page.emulateMedia({ reducedMotion: null });
      if (spin !== "none") throw new Error("the orb still moves with reduced motion on");
    });

    await step("stop everything", async () => {
      await page.click("#stop-all");
      await page.locator("#stopped-banner").waitFor({ state: "visible" });
      await tab("Chat");
      await say(`use echo stopped-${round}`);  // with everything stopped, the tool is refused, not run or asked about
      await lastAnswer().filter({ hasText: "Atlas is stopped" }).waitFor({ timeout: 15000 });
      if (await page.locator("#pending-inline .approval").count()) throw new Error("asked for permission while stopped");
      await page.click("#unlock");
      await page.locator("#stopped-banner").waitFor({ state: "hidden" });
      await page.keyboard.press("Control+Alt+X");  // the shortcut stops everything too
      await page.locator("#stopped-banner").waitFor({ state: "visible" });
      await page.click("#unlock");
      await page.locator("#stopped-banner").waitFor({ state: "hidden" });
      await tab("Activity");  // where the next step (undo) starts
    });
    await step("undo", async () => {
      const f = join(data, "workspace", "notes", `round-${round}.txt`);
      if (!existsSync(f)) throw new Error("the file written earlier is not on disk");
      await page.locator("#undo-list tr", { hasText: `notes/round-${round}.txt` }).first().waitFor();
      for (let i = 0; i < 20 && existsSync(f); i++) {
        const [r] = await Promise.all([
          page.waitForResponse((x) => x.url().endsWith("/api/undo") && x.request().method() === "POST"),
          page.click("#undo-last")]);
        if (!r.ok()) throw new Error(`undo refused: ${(await r.json()).detail}`);
        await page.locator("#undo-msg.ok").waitFor();
      }
      if (existsSync(f)) throw new Error("undo did not remove the file Atlas created");
      await page.locator("#undo-list tr", { hasText: `notes/round-${round}.txt` }).waitFor({ state: "detached" });
    });
    await step("erase my data", async () => {
      await tab("Settings");
      await page.check('#erase-what input[value="file_versions"]');
      await page.check('#erase-what input[value="screenshots"]');
      await page.click("#erase-go");
      await page.locator("#s-msg", { hasText: "Erased: file_versions, screenshots" }).waitFor();
    });
    await step("turn off", async () => {
      answer = true;
      await page.click("#turn-off");
      await page.locator("h2", { hasText: "Atlas is off" }).waitFor();
      const code = await Promise.race([atlas.exited, sleep(15000).then(() => "still running")]);
      if (code === "still running") throw new Error("Atlas did not exit after Turn off");
      if (await health()) throw new Error("Atlas still answers after Turn off");
    });
    if (errors.length) throw new Error(`round ${round}: errors in the window: ${errors.join(" | ")}`);
    if (/Traceback/.test(atlas.log)) throw new Error(`round ${round}: Atlas printed an error: ${atlas.log.slice(-800)}`);
  } catch (e) {
    failure = e.message;
    await page.screenshot({ path: join(data, "failure.png") }).catch(() => {});
    atlas.kill();
  }
  await page.close();
  if (round % 20 === 0 || failure) console.log(`round ${round}: ${failure ? "FAILED" : "ok"}`);
}
await browser.close();
const rounds = failure ? Object.values(passed)[0] : ROUNDS;
const line = FEATURES.map((f) => `${f} ${passed[f]}/${ROUNDS}`).join(", ");
const summary = `End to end, ${CHANNEL || "chromium"}: ${failure ? "FAILED" : `${ROUNDS} of ${ROUNDS} rounds passed`}. ${line}`;
console.log(summary);
if (process.env.GITHUB_STEP_SUMMARY) writeFileSync(process.env.GITHUB_STEP_SUMMARY, summary + "\n", { flag: "a" });
if (failure) { console.log("FAILURE: " + failure + "\n(screenshot: " + join(data, "failure.png") + ")"); process.exit(1); }
