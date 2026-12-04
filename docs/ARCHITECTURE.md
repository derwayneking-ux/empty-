# Architecture and roadmap

"Atlas" is a placeholder name. Change it with `ASSISTANT_NAME`; nothing else depends on it.

## 1. Research summary (November 2026)

| Question | Finding | Decision |
|---|---|---|
| Durable orchestration | LangGraph's durable execution checkpoints graph state after each step (SQLite and Postgres savers exist) and supports human-in-the-loop interrupts. ([docs](https://docs.langchain.com/oss/python/langgraph/durable-execution)) | Stage 1 uses a small purpose-built engine with the same model: every step checkpointed to SQLite, interrupts for approval, resume after restart. It has no framework dependency and is fully covered by tests. The engine's state is a plain transcript plus a phase, so moving the specialist-agent graph (stage 3) onto LangGraph stays open if its sub-graph and fan-out features earn their weight. |
| Desktop shell | Tauri 2 uses the OS webview and a Rust core (small binaries, strict capability-based permissions); Electron bundles Chromium and Node (bigger, but identical rendering everywhere). | **Tauri 2.** The heavy lifting lives in the Python core anyway, and Tauri's deny-by-default permission model fits the security goals. |
| Vector search on SQLite | `sqlite-vec` keeps vectors inside the same SQLite file, which is enough for personal-scale memory; LanceDB is stronger past millions of vectors. ([comparison](https://www.pistack.xyz/posts/2026-10-13-embedded-vector-search-lancedb-sqlite-vec-pgvector-guide/)) | **sqlite-vec** for stage 4, with SQLite FTS5 for hybrid keyword search. One file to back up, inspect, export and delete. |
| Computer control | OSWorld results show agents improve sharply when they use accessibility trees and native APIs rather than raw pixels alone ([OSWorld-Verified](https://yutori.com/leaderboards/osworld-verified.md), [Epoch analysis](https://epoch.ai/publications/what-does-osworld-tell-us-about-ais-ability-to-use-computers)). | Stage 2 is **accessibility-first**: Windows UI Automation, macOS AX API, Linux AT-SPI, then app-specific APIs, with screenshot + vision as the fallback. Every action is followed by an observation to check it worked. |
| Browser | Playwright gives reliable, scriptable Chromium/Firefox/WebKit control with accessibility snapshots. | Stage 2 uses Playwright Chromium in separate, network-restricted sessions. Page text is always wrapped as untrusted content. |
| Groq | OpenAI-compatible endpoint at `https://api.groq.com/openai/v1`; Llama 3.x and Qwen3-32B were deprecated in 2026 in favour of `openai/gpt-oss-20b` and `openai/gpt-oss-120b`. ([OpenAI compatibility](https://console.groq.com/docs/openai), [changelog](https://console.groq.com/docs/changelog)) | Defaults: fast = `openai/gpt-oss-20b`, reasoning/coding = `openai/gpt-oss-120b`, STT = `whisper-large-v3-turbo`. All overridable by env. |
| Fish Audio | `POST https://api.fish.audio/v1/tts`, bearer auth, `model` header (default `s2.1-pro`), JSON body with `text`, `reference_id`, `format`, `latency`, `prosody.speed` (0.5 to 2.0). ([docs](https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech)) | Implemented as the TTS adapter. |
| Other providers you supplied | BazaarLink (OpenAI-compatible base URL) and Meta's responses endpoint (`muse-wonder-1.0`, `muse-ember-1.0`). | Adapters for both. The Meta tool-call format is assumed to follow the OpenAI Responses convention; confirm once you have a working key. |

## 2. System shape

```
┌──────────────── Desktop (Tauri 2 + React/TS) ────────────────┐
│ Home (orb, chat, voice) · Tasks timeline · Approvals ·      │
│ Computer · Security centre · System health · Settings        │
└──────────────┬──────────────────────────────▲───────────────┘
               │ HTTP + SSE on 127.0.0.1 only │
┌──────────────▼──────────────────────────────┴───────────────┐
│ Core service (Python, FastAPI)                               │
│  Mode router ─► Engine: plan → act ⇄ tools → verify → answer │
│                  │ checkpoints every step to SQLite           │
│  Permission policy (risk × autonomy) ─► approval queue        │
│  Audit log (hash chain) · Emergency stop · Redaction         │
│  Model router (role → provider adapter)                      │
│    Groq · BazaarLink · Meta responses · (more via adapters)  │
│  Voice: Fish Audio TTS · Groq Whisper STT                    │
│  Tools: files (sandboxed) · shell (classified) · system      │
│  Computer controller ─► backend (Linux: AT-SPI, xdotool;     │
│    Windows: UI Automation + SendInput + Win32; macOS: TBD)  │
│  Browser manager ─► Playwright Chromium, named sessions,     │
│    network policy                                            │
└──────────────────────────────────────────────────────────────┘
```

Key rules the code enforces, not just the prompt:

- **Policy beats the model.** Each tool declares its risk per call (read, write, execute_safe, execute, destructive, privileged, external). `security.decide()` maps risk and autonomy to allow, ask or deny. Destructive, privileged, external and arbitrary execution always ask, even in Autonomous mode. A prompt injection can make the model *request* a deletion; it cannot make it happen.
- **Untrusted content is labelled.** File contents and command output are wrapped in `<untrusted_content>` and scanned for instruction-like text.
- **Observe, don't assume.** File writes and deletes re-check the disk and report what they saw. A verifier pass checks the draft answer against the tool observations and can send the work back once, then marks it `incomplete` instead of pretending.
- **Durable by default.** Run state (transcript, phase, pending tool calls) is checkpointed after each step. After a crash, autonomous runs resume; others wait for the user.
- **Secrets stay out.** Keys come only from environment variables, are redacted from logs and errors, and are never returned by the API.
- **Local API hardening.** Loopback bind, Host allowlist (DNS-rebinding defence), and a required custom header on mutations (CSRF defence via CORS preflight).

## 3. Computer control and browser (stage 2)

**Act, observe, verify.** Every desktop action goes through `ComputerController`, which:

1. checks the target window is focused before sending input (a process match only counts when the
   app has one window, so a dialog is never confused with its parent);
2. performs the action through the platform backend;
3. polls the accessibility tree and window list until something changes, then waits a little longer
   for the change to settle, and falls back to a screenshot hash when the tree says nothing;
4. returns an `ActionResult` with `verified` set to true, false or none (no change observed), the
   list of observed changes (new dialogs, windows, titles, text and state) and a screenshot id.

**Accessibility first.** On Linux the controller reads the AT-SPI tree through a small helper run
under a system Python that has `pyatspi` (the app's own virtual environment usually cannot import
it). Element references look like `pid:0/3/1` and are checked against the expected role and name
before use, so a stale reference fails instead of clicking the wrong thing. Input uses `xdotool`,
screenshots use `mss`, the clipboard uses `xclip`, OCR uses `tesseract`. Screenshot pixels are
converted to desktop coordinates explicitly, so scaling and multiple monitors do not shift clicks.

**Risk by target, not by tool.** The same click can be harmless or destructive. The tools look at
what they are about to touch: a terminal makes typing count as running a command; labels such as
Delete, Remove or Don't save are destructive; Send, Pay, Buy, Publish or Upload are external;
password fields and system settings are privileged; key combinations such as Alt+F4 are
destructive. A new `control` level covers ordinary clicks and typing: denied in Assist, asked in
Copilot, allowed in Autonomous.

**Application registry.** Built-in categories (text editor, terminal, file manager, browser,
calculator, office apps, code editor, settings) plus `.desktop` discovery. A missing app produces a
clear error with installed alternatives, which is how the engine recovers.

**Browser.** `BrowserManager` drives Playwright Chromium. Each named session is its own browser
context with its own cookies, saved to the data directory. A network policy intercepts every
request and blocks localhost, private, link-local and non-web addresses unless allowed. Element
risk is decided from the live DOM: a POST form submit or an upload is external, a GET form or a
link is a safe navigation, a password field is privileged. JavaScript dialogs are dismissed and
reported; downloads land in the workspace.

**Run limits.** Each run has limits on steps, tool calls, active time and repeated failures. An
identical call that already failed the allowed number of times is blocked, so a confused model
cannot loop.

## 4. Roadmap (eight stages)

| Stage | Scope | Exit test |
|---|---|---|
| **1. Core foundation** (done) | Engine, modes, providers, security basics, files/shell/system tools, command-centre UI | Core, UI unit and browser end-to-end tests |
| **2. Real computer control** (this stage) | Accessibility adapters, input, windows, screenshots and OCR, change and dialog detection, application registry, Playwright browser | Part XIV computer and browser tests on a real Linux desktop (see REQUIREMENTS.md). Windows adapter has a CI test suite but still needs validation on the target PC; macOS adapter remains to build. |
| 3. Agent ecosystem | Agent registry toward the 47 logical roles, delegated task records, per-agent permissions, core keeps final say | Delegated research with verified hand-offs |
| 4. Memory and knowledge | Preferences, episodic, semantic, project and procedural memory; document indexing with citations; Memory centre | Remembers a correction across restarts; delete really deletes |
| 5. Voice and multimodal | Streaming STT/TTS, interruption, wake word, PDFs, Office files, images, audio, video | Voice round trip; document Q&A |
| 6. Advanced autonomy | Background jobs, scheduling, notifications, quiet hours | Task survives reboot and finishes on schedule |
| 7. Learning and skills | Versioned, tested, reviewable skills with rollback | Skill created, tested, approved, rolled back |
| 8. Complete product | Security centre, integration manager (MCP, email, calendar), keychain, dashboards, benchmarks | OSWorld, WebArena, BrowserGym, SWE-bench runs |
