# Atlas (working name)

A personal AI system that plans, acts on your computer within the permissions you set, checks
its own work and tells you honestly what it did. This repository contains the central core, desktop app,
computer control and browser automation, alongside work in progress across additional stages. The unified
product, communication and delivery direction is in the **[Atlas Master Plan](docs/ATLAS_MASTER_PLAN.md)**.
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the architecture,
[docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) for the state of every required test scenario, and the
**System** page in the app for live feature status.

> "Atlas" is a placeholder. Set `ASSISTANT_NAME` to rename the assistant everywhere in the UI.

## What works today

- **Core service** (`core/`, Python + FastAPI): plan → act → verify engine with modes
  (fast, deep, research, engineering, autonomous, emergency), SQLite checkpoints, pause, resume,
  cancel, restart recovery and short-term conversation memory.
- **Live HUD**: a full-screen JARVIS-style display with an animated reactor, live system telemetry, running-task cards and
  hands-free voice ("Atlas, …"). Research tasks can be presented as blocks; "make me a snake game" builds a working app shown in a
  sandboxed frame; a configured Vapi account can be asked to place an outbound call after you press Place call. The live provider path is not verified in this source archive; the automated Vapi tests use mocked HTTP responses.
- **Everyday help**: to-dos with timed reminders (spoken, and a card on any page), Atlas calendar events plus a read-only Google/Outlook iCal feed, email through IMAP/SMTP with an app password (every send waits for approval), and a searchable memory centre where saved facts/preferences can be inspected and deleted.
- **Morning briefing**: at the time you pick (Settings, Morning briefing) or when you say "call me at 7", Atlas reads your new email, today's calendar and to-dos, tells you what matters and who needs you, and can request a call to your number through a configured Vapi account. Live telephony has not been verified in this source archive. Replies it writes wait as drafts until you press Send.
- **Phone Link companion**: pair a phone or tablet by QR code on the same Wi-Fi (or Tailscale) to chat, approve or stop tasks, see today and to-dos, and read the briefing. Only paired phones get in; settings, keys and PC control stay on the PC. The phone browser blocks the microphone on a plain-HTTP link, so type or use the keyboard's dictation there. This companion does not make Atlas a live call-audio endpoint.
- **Settings in the app**: rename the assistant (the wake word follows), say what it calls you, pick the AI brain, add or remove keys,
  link email, calendar and calls, start at sign-in, check for updates, and "Reset for a new person" (clears names, keys and, by
  default, the previous person's to-dos, calendar, memories and email sign-in).
- **Lives on the PC (Windows)**: one Setup.exe, per-user, no admin. It starts quietly at sign-in, sits in the notification area
  (Open, Pause listening, Check for updates, Turn off), only one copy runs, and closing the window keeps it running so reminders
  still arrive. Updates come from a `latest.json` link; the installer's SHA-256 must match before it runs.
- **Model providers** behind adapters: Groq, OpenRouter, LLM Gateway, BazaarLink (OpenAI-compatible),
  Claude (official Anthropic SDK, with server-side refusal fallback) and Meta's responses API, routed per role (fast, reasoning, coding). Fish Audio TTS and Groq Whisper STT for voice.
- **Security**: risk-based permissions (Assist, Copilot, Autonomous), approval queue, hash-chained
  audit log, emergency stop, untrusted-content labelling, file sandbox, secret redaction.
- **Tools**: list, read, search, write and delete files; run shell commands (classified by risk);
  system info.
- **Computer control** (Linux): reads apps through the accessibility tree (AT-SPI), clicks, types,
  presses shortcuts, drags, scrolls, uses the clipboard, opens and switches apps and windows, takes
  screenshots (kept on this computer) and runs OCR. Every action is checked afterwards and reported
  as verified, not verified or unconfirmed. An application registry finds installed apps and
  suggests alternatives when one is missing. Windows uses UI Automation, SendInput and Win32 (see
  docs/REQUIREMENTS.md for what its tests cover). macOS is not built yet; the app says so instead
  of pretending.
- **Browser automation** (Playwright Chromium, separate from your own browser): open, read, search,
  click, fill forms, tabs, downloads, isolated named sessions. Local and private addresses are
  blocked. Submitting a POST form, pressing Send/Buy/Publish or uploading a file always asks first.
- **Limits per run**: steps, actions, time and repeated failures (an identical failing action is
  blocked rather than retried forever).
- **Desktop app** (`desktop/`, React + TypeScript, Tauri 2 shell): home with live core state, chat,
  push-to-talk, task timeline with verified badges and screenshots, approvals, computer-control
  page, security centre, system health and feature status. A welcome screen takes your AI key on
  first run (checked with the provider, saved to your own settings file, used without a restart).
- **Earth view**: a 3D globe you drive by voice or text ("show me the earth", "satellite view",
  "show me New York", "show me earthquakes", "where is the space station", "zoom out"), with live
  USGS earthquakes, the space station's position, place search (OpenStreetMap) and street-level
  satellite imagery (Esri). The globe works offline; live data and imagery need the internet.

- **Combined in from other projects** (see `third_party/README.md` for sources and licences):
  - **Skills page**: skill packs Atlas follows when a job matches (Superpowers, Caveman, Atlas's own game-dev skills, and
    your own `SKILL.md` folders). Instructions only: no new powers, same approvals.
  - **Talk styles** in Settings: Normal, Terse, Ultra terse. Warnings and anything that cannot be undone stay in full
    sentences. Settings also has a **JARVIS preset** (named JARVIS, calls you "sir").
  - **Game dev page**: a finder over 1,039 game-dev tools, the GameDevMind technology map, guides, a Minecraft crafting
    planner, and the status of the two Unreal Editor bridges (tested against simulated plugins only).
  - **Prompt library**: ready-made requests; Use puts one in the Home box. Also works from a paired phone.
  - **MCP servers, OpenClaw-style**: paste a config from Claude Desktop, OpenClaw or VS Code, or `mcp add` lines; turn
    servers on and off, set time limits and a tool filter, run Doctor or Probe. A one-click **OpenClaw** preset asks an
    OpenClaw agent to do a job (it runs `npx -y openclaw-mcp@2.0.0`, so it downloads that package from npm the first
    time and needs Node.js). Every MCP tool call asks you first. Not yet tried against a real MCP server or gateway.

Everything not listed is on the roadmap and marked `not started` in the app.

## Install on Windows (no Python needed)

Download **Atlas-Setup** from the repository's
[windows-latest pre-release](../../releases/tag/windows-latest), double-click it, then open Atlas
from the desktop icon. It opens in its own window and asks for your key on first run. There is no zip to unpack.
The repository is private, so only people with access can download it; sharing Atlas with others needs a public
download page (then paste its `latest.json` link in Settings, Updates, and installs update themselves).
`packaging/windows/START-HERE.txt` is the plain-language guide.

## Run it from source

Requirements: Python 3.11+, Node 20+, and for the native window, the
[Tauri prerequisites](https://v2.tauri.app/start/prerequisites/) (Rust and your OS webview).

```bash
# 1. Keys go in the environment, never in code. Copy and fill in at least one LLM key.
cp .env.example .env    # then edit .env
set -a; . ./.env; set +a

# 2. Core
#    Linux computer control also needs (Debian/Ubuntu names):
#    sudo apt install at-spi2-core python3-pyatspi gir1.2-gtk-3.0 xdotool xclip tesseract-ocr
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e "core[dev]"
python -m playwright install chromium               # for browser automation
python -m atlas_core                                # listens on 127.0.0.1:8765

# 3a. Desktop app (native window; starts the core itself if it isn't running)
cd desktop && npm install && npm run tauri dev

# 3b. Or in a browser: build once and the core serves the UI at http://127.0.0.1:8765
cd desktop && npm install && npm run build
```

## MCP servers from a terminal

`atlas mcp` follows OpenClaw's `openclaw mcp` commands, so lines from its docs work after changing the program name:

```
atlas mcp list
atlas mcp add docs --url https://mcp.example.com/mcp --transport streamable-http --include 'search,read_*'
atlas mcp add local-tools --command node --arg ./dist/mcp-server.js --cwd /srv/openclaw-tools
atlas mcp doctor docs --probe        # check settings; --probe connects (and starts a local server's program)
atlas mcp disable docs               # enable / remove work the same way
atlas mcp import servers.json        # a config from Claude Desktop, OpenClaw (mcp.servers) or VS Code; "-" reads stdin
```

Servers are kept in `mcp_servers.json` in your Atlas data folder (private to you). From source, run
`python -m atlas_core.launcher mcp …` in `core/`.

## Tests

```bash
cd core && pytest                 # engine, policy, tools, providers, API, computer, browser
# Real-desktop tests need an X display and D-Bus session; without them they are skipped, not passed:
cd core && xvfb-run -a dbus-run-session -- pytest -rs     # 84 tests
cd desktop && npm test            # UI unit tests
cd desktop && npm run e2e         # browser end-to-end tests against the real core
```

The end-to-end tests run the real core and UI. The language model is replaced by a scripted test
double (`ASSISTANT_LLM_PROVIDER=scripted`) so results are deterministic; the UI shows a
"TEST PROVIDER" banner whenever it is active. Provider adapters are tested against mocked HTTP
that follows each provider's documented API; they have not yet been verified against the live
services (see the feature table for each item's status).

## Configuration

All settings are environment variables; [.env.example](.env.example) lists and explains each one.
The stage 2 additions:

| Variable | Default | Meaning |
|---|---|---|
| `ASSISTANT_COMPUTER_CONTROL` | `on` | Turn desktop control tools on or off |
| `ASSISTANT_APP_ALLOWLIST` | empty | Apps that may be opened without asking (in Copilot mode) |
| `ASSISTANT_ALLOW_SCREEN_TO_VISION` | `off` | Let screenshots go to the vision model without asking each time |
| `ASSISTANT_ATSPI_PYTHON` | auto | Python that can import `pyatspi`, if auto-detection fails |
| `ASSISTANT_BROWSER` | `on` | Turn browser automation on or off |
| `ASSISTANT_BROWSER_HEADLESS` | `auto` | Show the browser window when a display exists |
| `ASSISTANT_BROWSER_ALLOW_LOCAL` | `off` | Allow localhost and private network pages |
| `ASSISTANT_MAX_ACTIONS` | `60` | Tool calls per run |
| `ASSISTANT_MAX_RUN_SECONDS` | `1800` | Active time per run (time waiting for you is not counted) |
| `ASSISTANT_MAX_RETRIES` | `2` | Identical failures before an action is blocked |

## Security notes

- Never commit `.env`. Keys are read from environment variables only and are redacted from logs.
- Keys pasted into chats or tickets should be treated as compromised: revoke and regenerate them.
- The core binds to `127.0.0.1` only and rejects requests from other hosts and cross-site pages.
- Desktop actions are judged by their target: typing into a terminal counts as running a command,
  "Delete" buttons are destructive, "Send"/"Buy" buttons are external, password fields and system
  settings are privileged. Those always ask, even in Autonomous mode.
- Web page text is wrapped as untrusted content, and instruction-like text is flagged to the model.
- MCP servers: every tool call asks; a local server starts without Atlas's keys in its environment; the tool filter is
  enforced on every call. See `docs/SECURITY_REVIEW.md` for the 4 Dec review and the risks that remain.
