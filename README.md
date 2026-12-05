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

- **Chat and voice.** Type, or press 🎤 to speak; tick *Read answers aloud* to hear replies. Voice uses the speech
  support built into Edge, so it needs no extra key.
- **Built-in tools.** Atlas can remember facts you ask it to keep (see and delete them in Settings → *What Atlas
  remembers*), read and list files in its own folder (`Documents\Atlas`) and save files there (it asks first),
  search the web and read web pages (it asks first each time), work out arithmetic exactly, and knows the date and
  time. Conversations are kept when Atlas restarts; **New conversation** clears them.
- **AI providers.** Groq (free tier), Claude (Anthropic; default model `claude-opus-5-5`, with server-side refusal
  fallbacks), OpenAI, OpenRouter. Keys are saved in a file only you can read and are never shown again or logged.
- **Talk styles.** Normal, Terse or Ultra terse ("caveman mode"). Warnings, anything that cannot be undone, and
  anything sent or saved stay in full sentences. Settings also has a **JARVIS preset** (named JARVIS, calls you "sir").
- **MCP protocol.** Speaks the current MCP revision (2026-07-28, stateless: no handshake, routing headers on every request) and falls back to the handshake era (2025-11-25 and earlier) the way the official SDKs do, so both new and older servers work.
- **MCP servers, OpenClaw-style.** Paste a config from Claude Desktop, OpenClaw (`mcp.servers`) or VS Code, or
  `openclaw mcp add …` lines. Per server: on/off, connect and request time limits, and a tool filter
  (`toolFilter.include` / `exclude`, e.g. `search`, `read_*`). **Doctor** checks the settings; **Probe** connects and
  lists the tools. A one-click **OpenClaw** preset asks an OpenClaw agent to do a job (it runs
  `npx -y openclaw-mcp@2.0.0`, so it needs Node.js and downloads that package from npm the first time).
- **Permissions.** Every MCP tool call, starting a local MCP server, saving a file, a web search and reading a web page wait for **Allow once** or **Don't allow**
  (unanswered after 5 minutes counts as no). A tool the filter excludes is refused without asking. The **Activity**
  page lists what Atlas did.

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

