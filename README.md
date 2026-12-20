# Atlas

A lean personal assistant for Windows: chat by typing or by voice, tools from other apps through MCP servers
(OpenClaw-style settings), and a permission prompt before anything is started or done through another app.

## Install (Windows)

1. Download `Atlas-Setup-….exe` from the latest successful **Build and test** run (Actions tab → the run →
   *Artifacts* → **Atlas-Setup**) and unzip it.
2. Double-click the installer. It installs for you only, no admin needed. If Windows SmartScreen warns, click
   **More info → Run anyway** (the installer is not code-signed).
3. Open **Atlas** from the desktop or Start menu. Paste an AI key (Groq has a free tier) and start talking.

Closing the Atlas window normally turns it off. Edge sometimes hands the window to another of its own processes, and then Atlas keeps running in the background; **⏻ Turn off Atlas** in the window, or **Stop Atlas** in the Start menu, always stops it. Settings, MCP servers and the
activity log are in `%LOCALAPPDATA%\Atlas`; delete that folder to reset Atlas completely.

**If Atlas does not open:** look in `%LOCALAPPDATA%\Atlas\atlas.log`. A start-up error is also shown in a message
box. If port 8765 is taken by another program, Atlas uses another port by itself. Atlas opens in Microsoft Edge's
app mode; without Edge or Chrome it opens in your default browser.

## What it does

Open the **Capabilities** page in Atlas for the full, honest list: each capability says how it was tested, and
anything not built yet says so.

- **Home dashboard.** Greeting, "Ask Atlas anything", quick actions (research, check my computer, plan a mission,
  prepare my day, talk to me), live system status with a one-click diagnosis, AI brains, current mission, reminders
  and recent activity.
- **AI brains.** Groq (free tier), Claude (default model `claude-opus-5-5`, with server-side refusal fallbacks),
  OpenAI, OpenRouter and **local AI with Ollama** (offline, no key: type `local` as the key). In Automatic mode quick
  questions go to the fastest brain you have and complex ones to the strongest; the conversation carries over when
  the brain changes. **Council** (tick it in Chat): several brains answer independently and the strongest compares,
  checks and merges their answers. **Double-check answers** (Settings): a second pass corrects mistakes.
  Every build runs Atlas against a **real AI brain** (llama3.2 through Ollama): a real answer, real calculator use,
  memory, a write after permission, a refused write that leaves nothing, undo, a mission, and real-world requests
  judged by what really happened: a computer diagnosis, "prepare my day", a reminder, a calendar event, saving a
  contact and calling them, finding and moving duplicates, watching a file, a PowerPoint deck, a translation and web
  research.
- **Missions.** Give Atlas one objective. It plans the steps, does the work with all its tools (asking before
  anything sensitive), retries a failed step with a different approach, makes a new plan when a step keeps failing,
  verifies the result and writes a report with evidence (saved in `Documents\Atlas\Missions`). The verdict rests on
  facts Atlas checks itself (the files the objective names exist, are not empty and are not garbled), not on the AI's
  word; when the check finds something missing, Atlas plans that work and checks again. A mission of three or
  more steps compares two plans before starting and keeps the better one, saying why. Missions survive restarts and
  can be resumed; several can run at once. Steps that do not depend on each other run at the same time, and a big
  part of a big objective runs as its own child mission (stopping the parent stops it). Small local models fail missions often: use Claude or OpenAI for missions
  that matter.
- **Phone and other devices** (off until you turn it on). Settings → Phone and devices runs a separate HTTPS server
  for paired devices on your home network (or anywhere with Tailscale; no router ports). Atlas makes its own
  certificate authority, limited to private addresses, so the phone trusts it with no warning once installed. Pair
  with a code or QR; each device has its own login, and approving or seeing the screen are per-device switches. The
  phone app installs to the home screen and has chat (with an offline queue), share-to-Atlas, files from the PC and
  a media remote. Several computers can pair with each other; an always-on home base can wake your PC
  (`docs/home-base.md`).
- **At the desk.** Atlas knows when you are away (keyboard and mouse, no camera) and holds spoken reminders until
  you are back; it stops the moment you move the mouse while it works and remembers what you did instead; it reads
  your Windows notifications, shows your graphics card, cleans noisy recordings before transcribing, runs untrusted
  scripts in Windows Sandbox, learns a task you show it ("watch me do this", never your typing), opens your next
  meeting, and adds a model you trained yourself (`docs/train-your-own-model.md`). Opt-in: "Hey Atlas" and approving
  by voice with an on-screen code.
- **Caribbean voices.** A consented recording tool (Voices page): every speaker agrees first; 15 everyday sentences
  plus free speech; recordings stay on this computer; exports include only speakers who agreed to sharing, with no
  names. For testing and improving speech recognition for Caribbean voices.
- **Device checks.** `docs/device-checklist.md` lists what to try once on your own laptop and phone.
- **Measuring and tuning.** Settings → Tune Atlas's instructions scores Atlas's own instructions on a small test
  set, asks your strongest brain for better versions and scores them; a better one waits for your approval (trial
  runs change nothing, and the safety rules are not tunable). Small fixed samples of two public benchmarks (GSM8K
  maths word problems and the Berkeley Function-Calling Leaderboard) compare brains on the same questions:
  `python tests/benchmark_check.py [model]`, run in CI with the local brain.
- **Operating the computer (Windows).** Open apps (any Start-menu app), list, focus and close windows, type, press
  keys and click; screenshots stay on your computer and can be compared to verify an action changed the screen, or
  shown to a vision-capable AI to read text and find buttons. **Buttons, menus, fields and checkboxes** are read and
  operated by name through Windows UI Automation (fill in a form, tick a box, press a button), and **browser tabs**
  can be listed, switched and closed. **Install programs** with winget (always asks). System status and diagnosis with
  safe fixes. **App knowledge cards** (shortcuts, where things are, traps to avoid) for 14 common apps go with
  every step that operates one.
- **Camera** (📷 in Chat): one picture, only when you press the button and say yes; the camera goes off at once and
  location data is removed before the picture goes to your AI brain.
- **Documents and files.** Create Word, Excel, PowerPoint and PDF files and read them back; find files by name or
  content; find duplicates; move files (never overwriting). **Undo** (Activity page) reverses the newest change Atlas
  made to files, one at a time, and never overwrites. Files live in `Documents\Atlas`.
- **Research.** Web search and page reading, and deep research reports with numbered citations saved as files.
- **Your notes app.** Point Settings at your Obsidian vault (or any folder of Markdown notes): Atlas searches, reads
  and adds to your notes. It only ever appends or starts a note, never replaces or deletes one.
- **Studio: audio, video and translation.** Audiobooks and scripts read by the Windows voices with natural pauses and
  livelier dialogue; music under a narration that dips while someone speaks; offline captions (.srt) and
  transcription; translation of a document into another language, read aloud by a Windows voice for that language
  if you have one. **Video** (with the free ffmpeg, which Atlas installs if you allow it): trim, cut out, join, make
  vertical for TikTok/Reels/Shorts, add music or captions, and "what happens in this clip?". Edits are always new
  files; the original is never changed.
- **Memory and reminders.** Atlas remembers what you ask it to (see and delete it on the Memory page); reminders pop
  up and can be spoken when due; the daily briefing covers the day, calendar, reminders, missions and computer health.
- **Calendar, email and calls.** Atlas's own calendar, with .ics import and export for Outlook, Google and Apple
  Calendar. **Email** through your own account (Settings → Email: your provider's SMTP server and an app password,
  stored protected); every message asks first and a copy is kept. With the incoming (IMAP) server too, **email
  triage** sorts your unread mail (it stays unread) into needs you / reply when you can / for your information /
  can wait, and saves suggested replies as drafts in your Drafts folder; Atlas never sends a draft. **Calls** open in your calling app (Phone Link)
  after you approve; Atlas cannot speak on the call.
- **Voice.** Speak (🎤), hear answers in the Windows voice and speed you choose, and **hands-free** mode listens again
  after each answer; speaking interrupts Atlas. Uses the speech support built into Edge.
- **Talk styles.** Normal, Terse or Ultra terse ("caveman mode"); warnings and anything that cannot be undone stay in
  full sentences. **JARVIS preset** in Settings.
- **MCP servers, OpenClaw-style.** Speaks the current MCP revision (2026-07-28) and falls back to older servers the
  way the official SDKs do. Paste a config from Claude Desktop, OpenClaw (`mcp.servers`) or VS Code, or `openclaw
  mcp add …` lines; on/off, time limits, tool filters (`search`, `read_*`), **Doctor** and **Probe**, and a one-click
  **OpenClaw** presets: OpenClaw's own server (`openclaw mcp serve`; needs OpenClaw installed and set up) or the
  community bridge (`npx -y openclaw-mcp@2.0.0`; needs Node.js). Remote servers by URL (`"url": "https://…/mcp"`)
  work too, with a header for the token if the server needs one.
- **Updates.** Settings → **Check for updates** asks GitHub whether a newer Atlas is published; nothing is downloaded
  or installed by itself.
- **Permissions.** Reading never asks. Saving files, operating apps and windows, typing and clicking, reading the web,
  research runs, starting programs and every MCP tool call wait for **Allow once** or **Don't allow** (no answer in
  5 minutes counts as no). The **Activity** page lists what Atlas did.

### From a terminal

`atlas-cli.exe` (installed next to Atlas.exe) follows OpenClaw's `openclaw mcp` commands:

```
atlas-cli mcp list
atlas-cli mcp add docs --url https://mcp.example.com/mcp --transport streamable-http --include "search,read_*"
atlas-cli mcp add local-tools --command node --arg ./dist/mcp-server.js --cwd C:\tools
atlas-cli mcp doctor docs --probe
atlas-cli mcp disable docs        (enable / remove work the same way)
atlas-cli mcp import servers.json (or - to read what you paste)
```

## Security and privacy

- The server listens on 127.0.0.1 only, refuses requests that name another host (DNS rebinding), needs the
  `x-atlas-client` header for every change, sends no cross-site (CORS) headers, and serves the window with a strict
  Content-Security-Policy. Everything from the AI or a server is shown as plain text, never as HTML.
- A local MCP server starts with a clean environment: your Atlas keys and other secrets in environment variables are
  not passed to it. Server answers are capped in size and handed to the AI marked as untrusted, so instructions
  hidden in them are treated as data.
- Settings and MCP files are written so only you can read them. On Windows, API keys are also encrypted with the
  Windows data protection API (DPAPI), so a copied settings file or a backup holds no usable key. Keys are removed
  from errors and from the activity log, which is capped at 2 MB.
- **Where your data goes:** your messages go to the AI provider you chose, and tool calls go to the MCP servers
  you added. A web search sends the search words to DuckDuckGo, and reading a page fetches it from its website;
  both ask you first. Pages on your own computer or local network are refused. If you use 🎤 speech input, Edge (or Chrome) sends your voice to Microsoft's (or Google's) online
  speech service to turn it into text; Atlas asks before the first use. Read-aloud uses Windows' voices. Atlas
  itself has no telemetry, no account and no analytics.
- **Erase my data** (Settings) deletes memory, conversations, old file versions, screenshots, camera pictures,
  reminders, calendar, missions, watches, decisions, contacts, workflows or the activity log, with every copy Atlas
  keeps. Screenshots stay on your computer (the newest 50 are
  kept) unless you ask Atlas to look at one, which asks first.

Remaining risks: a local MCP server is a program running as you (only add ones you trust; Probe asks first). The
OpenClaw preset pins openclaw-mcp 2.0.0, but npx picks its dependencies within their version ranges.

## Develop

```
python -m venv .venv && .venv\Scripts\activate     (Linux/macOS: . .venv/bin/activate)
pip install -e ".[dev]"
python -m pytest -q
python -m atlas            (opens the window; ATLAS_NO_WINDOW=1 to run without it)
```

End-to-end check (drives the real window like a person, every feature, then **Turn off**):
`node tests/e2e/e2e.mjs ROUNDS [msedge]` (needs Node.js and `npm install playwright`).

Builds use the exact package versions in `packaging/constraints.txt`, the versions the tests passed with.

Windows package: `pip install pyinstaller`, `pyinstaller --noconfirm packaging/atlas.spec`, then
`ISCC packaging\atlas.iss`. CI does this on every push and tests that the installed app starts, survives an upgrade
while running, and uninstalls cleanly.

## Names, licences and responsibility

- **Licences.** The installed app includes `THIRD-PARTY-LICENSES.txt` with the licence of every bundled package, of
  Python and of PyInstaller's launcher, and the Apache-2.0 licence of Caveman, which the talk styles adapt. See
  `NOTICE.md`.
- **Names.** "Atlas" is a working name: other products use it (for example OpenAI's ChatGPT Atlas browser and
  MongoDB Atlas). JARVIS is a Marvel character name, and "Caveman" is a trademark of Julius Brussee. That is fine
  for your own use; before publishing Atlas or giving it to others, pick your own product name and drop the
  JARVIS preset.
- **Costs and accounts.** API keys are yours: the AI provider bills you for what Atlas asks, under that provider's
  terms. MCP servers act with whatever access you give them.
- **No warranty.** Atlas asks before tools act, but an AI can be wrong. Check what you allow.

