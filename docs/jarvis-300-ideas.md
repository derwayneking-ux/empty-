# The JARVIS 300 ideas, in Atlas

Each idea from "JARVIS: 300 Upgrade Ideas and How to Build Them", and where it stands in Atlas. That document was written for a separate app; Atlas takes the ideas, not its code. The status is honest: an idea is only "in Atlas" when it works and has a test.

| Status | Ideas |
|---|---|
| ✅ In Atlas, tested | 86 |
| 🆕 New this session | 201 |
| ◐ Partly | 0 |
| ⏳ Not yet (free to build) | 0 |
| 💻 Needs your laptop or hardware | 0 |
| 💲 Paid: not without your OK | 5 |
| ✗ Not for Atlas | 8 |

## Part 1

| # | Idea | Status | Note |
|---|---|---|---|
| 1 | "Copy my log" | 🆕 New this session | Settings: Copy my log, keys removed |
| 2 | Safe-mode start. | 🆕 New this session | after two failed starts in a row, only the core; --safe |
| 3 | Automatic port choice. | ✅ In Atlas, tested | picks a free port by itself |
| 4 | Only one JARVIS at a time. | 🆕 New this session | An operating-system lock: only one Atlas, even when started twice at once; a second start opens the window |
| 5 | Watchdog restart. | 🆕 New this session | restarts a stuck Atlas, at most 3 times an hour |
| 6 | Health check with status lights. | ✅ In Atlas, tested | status light, /api/health, the Guardian |
| 7 | Daily database backup. | 🆕 New this session | a backup a day, kept a week |
| 8 | Repair option. | 🆕 New this session | Atlas.exe --repair (Start menu: Repair Atlas): damaged data from the backup, leftovers cleared, nothing lost |
| 9 | First-run checklist. | 🆕 New this session | Getting started checklist on Home |
| 10 | Manual update check. | 🆕 New this session | Check for updates button in Settings: asks GitHub for the latest release when pressed, never installs by itself (atlas/updates.py) |
| 11 | Finish and test call mode. | 🆕 New this session | Call mode (hands-free) tested in the browser robot with a fake microphone: barge-in, a full turn, listening again |
| 12 | "Hey JARVIS" | 🆕 New this session | opt-in wake words in the window (built; check on your device: docs/device-checklist.md) |
| 13 | Barge-in. | 🆕 New this session | Talking over Atlas for 300 ms (echo cancellation on) stops its speech and it listens; tested with a fake microphone |
| 14 | Streaming speech. | 🆕 New this session | spoken sentence by sentence |
| 15 | Voice picker and speed. | ✅ In Atlas, tested |  |
| 16 | Free backup voice. | ✅ In Atlas, tested | Windows voices work offline |
| 17 | Push-to-talk hotkey. | 🆕 New this session | hold Ctrl+Space, let go to send |
| 18 | Spoken approvals for low-risk steps. | 🆕 New this session | spoken yes for lookups, no for anything |
| 19 | Call history. | 🆕 New this session | call_history from the activity log |
| 20 | Real phone-number calls. | 💲 Paid: not without your OK | a phone number service costs money |
| 21 | Ready-made skills for your main apps. | 🆕 New this session | App skills: File Explorer folders, Office documents, your own Edge/Chrome address bar, Spotify search; each asks |
| 22 | Find any file by describing it. | ✅ In Atlas, tested | files_find |
| 23 | Clipboard history. | 🆕 New this session | opt-in, memory only, never passwords; real Windows check in CI |
| 24 | Window layouts by voice. | 🆕 New this session | window_arrange and window_layout; checked with Notepad on Windows in CI |
| 25 | Screenshots and screen recording on command. | 🆕 New this session | Screenshots (mss) and screen recordings on command (ffmpeg; asks each time, everything stays on the computer) |
| 26 | Named macros. | ✅ In Atlas, tested | workflows |
| 27 | Read my notifications. | 🆕 New this session | notifications_read from Windows's own store, read-only (built; check on your device: docs/device-checklist.md) |
| 28 | Install apps by voice. | ✅ In Atlas, tested | winget, asks first |
| 29 | Tidy a folder with undo. | ✅ In Atlas, tested | duplicates, move, undo |
| 30 | "Why is my laptop slow?" | ✅ In Atlas, tested | system_diagnose |
| 31 | Memory review screen. | ✅ In Atlas, tested |  |
| 32 | "Remember this" | ✅ In Atlas, tested |  |
| 33 | Search memory by meaning, not just words. | 🆕 New this session | local embedding model (nomic-embed-text); words as fallback; real check in CI |
| 34 | People cards. | ✅ In Atlas, tested | contacts |
| 35 | Project memory. | 🆕 New this session | Projects: switch, and its notes come first; new notes and to-dos filed under it; files in Projects/<name> |
| 36 | Quiet daily journal. | 🆕 New this session |  |
| 37 | Read a document and remember it. | 🆕 New this session | doc_remember: up to 10 facts, tagged with the document |
| 38 | Facts that expire. | 🆕 New this session |  |
| 39 | Move your memory to a new PC. | 🆕 New this session | export, import |
| 40 | Keep some memories local only. | 🆕 New this session | privacy level 'local AI only' on each memory (see A30) |
| 41 | JARVIS app icon on your phone. | 🆕 New this session | installable phone app (built; check on your device: docs/device-checklist.md) |
| 42 | HTTPS without the warning. | 🆕 New this session | Atlas's own name-constrained certificate authority (built; check on your device: docs/device-checklist.md) |
| 43 | Use JARVIS away from home, safely. | 🆕 New this session | Tailscale address added automatically; no router ports (built; check on your device: docs/device-checklist.md) |
| 44 | Share from the phone to JARVIS. | 🆕 New this session | share target + Send to Atlas (built; check on your device: docs/device-checklist.md) |
| 45 | Send files from the PC to the phone. | 🆕 New this session | send_to_phone + Files on the phone (built; check on your device: docs/device-checklist.md) |
| 46 | Phone as a remote control. | 🆕 New this session | media remote on the phone (built; check on your device: docs/device-checklist.md) |
| 47 | View your PC screen from the phone. | 🆕 New this session | screen view, per-device switch (built; check on your device: docs/device-checklist.md) |
| 48 | A separate login for each device. | 🆕 New this session | pairing code/QR, one key per device (built; check on your device: docs/device-checklist.md) |
| 49 | Offline queue on the phone. | 🆕 New this session | offline queue in the phone app (built; check on your device: docs/device-checklist.md) |
| 50 | Wake the PC from the phone. | 🆕 New this session | wake_computer (Wake-on-LAN) from another Atlas (built; check on your device: docs/device-checklist.md) |
| 51 | Reminders and timers that respect your sleep. | 🆕 New this session | quiet hours |
| 52 | "Brief me." | 🆕 New this session | with the weather for your home place |
| 53 | To-do list by voice. | 🆕 New this session |  |
| 54 | Calendar. | ✅ In Atlas, tested |  |
| 55 | Email triage. | 🆕 New this session | email_triage sorts unread mail (left unread), email_draft saves replies in Drafts; never sends |
| 56 | Study helper. | 🆕 New this session |  |
| 57 | Spending tracker. | 🆕 New this session |  |
| 58 | Habit tracker. | 🆕 New this session |  |
| 59 | Lecture and meeting notes. | 🆕 New this session | meeting_notes from .vtt/.srt captions or text |
| 60 | Web chores on autopilot. | 🆕 New this session | Web chores: check a site, compare prices across pages, fill a form (asks each time; never passwords, cards, Buy or Pay) |
| 61 | Story bible for your fictional universe. | 🆕 New this session | story_add, story_event, story_show, story_timeline; one bible per world |
| 62 | Writing room. | 🆕 New this session | Write page: saved as you type, Continue, critique, read aloud |
| 63 | Ebook builder. | 🆕 New this session | ebook_make: EPUB 3 with chapters, contents, cover |
| 64 | Kids' song pipeline. | 💲 Paid: not without your OK | music generation services cost money |
| 65 | Edit video by voice. | 🆕 New this session | video_edit: trim, cut out, join, vertical, square, mute, speed, music, captions, by asking (ffmpeg); originals kept |
| 66 | Automatic captions. | 🆕 New this session | captions_make: an .srt from a WAV, offline, timed from the speech in the recording; checked on real Windows in CI |
| 67 | Covers and thumbnails. | 🆕 New this session | cover_make: book, thumbnail, square, podcast, story |
| 68 | Shot lists for action videos. | ✗ Not for Atlas |  |
| 69 | Idea inbox. | 🆕 New this session |  |
| 70 | Pre-publish checklist. | 🆕 New this session | prepublish_check: plain rules, with line numbers |
| 71 | Lock your API keys away. | ✅ In Atlas, tested | keys are encrypted for your Windows account (DPAPI) |
| 72 | Activity log you can read. | ✅ In Atlas, tested |  |
| 73 | Panic button. | 🆕 New this session | Stop everything, Ctrl+Alt+X |
| 74 | Approvals expire instead of auto-approving. | ✅ In Atlas, tested | after 5 minutes it counts as no |
| 75 | Folder allow-list. | ✅ In Atlas, tested | only Atlas's own folder |
| 76 | Web pages can't give JARVIS orders. | ✅ In Atlas, tested | untrusted text is wrapped and never obeyed |
| 77 | Phone login protection. | ✗ Not for Atlas |  |
| 78 | Offline switch. | 🆕 New this session | Settings: offline switch, only the local brain, nothing online |
| 79 | Keys never appear in logs. | ✅ In Atlas, tested | keys are redacted from logs |
| 80 | Restore point before big changes. | 🆕 New this session | Restore point (Checkpoint-Computer, admin prompt) before installs, once a day; file changes already versioned |
| 81 | Orb that reacts to your voice. | 🆕 New this session | an orb for listening, thinking, speaking |
| 82 | Mini mode. | 🆕 New this session | from Ctrl+K; stays until Full window |
| 83 | Command palette. | 🆕 New this session |  |
| 84 | Themes. | 🆕 New this session |  |
| 85 | Properly formatted answers. | 🆕 New this session |  |
| 86 | Mission timeline. | ✅ In Atlas, tested |  |
| 87 | Accessibility. | 🆕 New this session | Every control named and labelled, visible focus, Skip to content, reduced motion everywhere, announcements; audited by the robot |
| 88 | First-time tour. | 🆕 New this session | a seven-stop tour after the welcome; again from Ctrl+K |
| 89 | Tray icon with status. | 🆕 New this session | tray icon with state and menu; real check in CI |
| 90 | Other languages. | 🆕 New this session | Settings: reply in 15 languages; speech input follows |
| 91 | Test on real Windows automatically. | ✅ In Atlas, tested | every build runs on real Windows |
| 92 | Code signing. | 💲 Paid: not without your OK | needs a certificate |
| 93 | Auto-update with rollback. | 🆕 New this session | Update now: SHA-256-checked installer from GitHub; a helper installs, runs the self-test, rolls back on failure (proven on Windows CI) |
| 94 | Plugin folder. | 🆕 New this session | Plugin folder: .py files approved in Settings for their exact contents (SHA-256); the AI cannot add or approve one; MCP servers too |
| 95 | Crash reports that stay on your PC. | ✅ In Atlas, tested |  |
| 96 | Speed profile. | 🆕 New this session | Settings: fast, balanced, best |
| 97 | Smaller installer. | 🆕 New this session | Installer 49 MB -> 30.2 MB: atlas-cli a 1 MB helper instead of a second copy; unused parts left out; size checked in CI |
| 98 | Sync settings between PCs. | 🆕 New this session | Settings sync folder (OneDrive works): send from one PC, take on the other; never keys or passwords; backed up first |
| 99 | Developer console. | 🆕 New this session | Activity: tool calls with results, filters, search |
| 100 | One-command release. | ✅ In Atlas, tested | CI builds the installer |
## Part 2

| # | Idea | Status | Note |
|---|---|---|---|
| A1 | Plan, then act. | ✅ In Atlas, tested |  |
| A2 | Check its own work. | ✅ In Atlas, tested |  |
| A3 | Compare several plans before choosing. | 🆕 New this session | Missions of 3+ steps get a second, different plan; a judge picks the better one and the report says why |
| A4 | Learn from mistakes. | ✅ In Atlas, tested |  |
| A5 | Say how sure it is. | 🆕 New this session |  |
| A6 | Ask itself several times for important answers. | ✅ In Atlas, tested |  |
| A7 | Break big goals into a mission tree. | 🆕 New this session | Mission tree: parallel steps (up to 3) and child missions one level deep |
| A8 | A budget for every mission. | 🆕 New this session | each mission stops when its token budget is spent |
| A9 | Rehearse before acting. | ✅ In Atlas, tested | simulation mode |
| A10 | Calculate, don't guess. | ✅ In Atlas, tested |  |
| A11 | Build a test set before anything else here. | ✅ In Atlas, tested | the real-AI check with a real model |
| A12 | Skill library. | ✅ In Atlas, tested | workflows |
| A13 | Tune its instructions against the test set. | 🆕 New this session | Settings: Tune Atlas's instructions (guidance, mission planner); A/B on a test set, you approve |
| A14 | Proposes fixes to its own code; you decide. | ✅ In Atlas, tested | improvement proposals |
| A15 | Failure log. | ✅ In Atlas, tested | tool record |
| A16 | Learn your preferences in the open. | ✅ In Atlas, tested |  |
| A17 | Train a small model on your own data. | 🆕 New this session | guide + local_model_import (built; check on your device: docs/device-checklist.md) |
| A18 | Turn mistakes into training examples. | 🆕 New this session | thumbs become downloadable training examples |
| A19 | Version everything, roll back anything. | 🆕 New this session | Setup changes become numbered versions; self-test marks good ones; one press goes back (files: undo; program: update rollback) |
| A20 | Hard limits it can never change. | ✅ In Atlas, tested |  |
| A21 | Knowledge graph. | ✅ In Atlas, tested |  |
| A22 | Memory of events, not just facts. | 🆕 New this session | episode_day: a day's conversations, tools, file changes and missions pulled together (yesterday, last Tuesday, 8 Dec) |
| A23 | Overnight tidy-up. | 🆕 New this session | once a day, only Atlas's own data folder |
| A24 | Look things up in several hops. | 🆕 New this session | lookup_deep: up to 5 hops (search, read a page found), the AI choosing each; only pages found are read; real sources only |
| A25 | Facts with dates. | 🆕 New this session |  |
| A26 | Every memory knows its source. | 🆕 New this session |  |
| A27 | Importance scores. | 🆕 New this session | pinned facts always reach the AI |
| A28 | Your own categories. | 🆕 New this session |  |
| A29 | Remember pictures and recordings. | 🆕 New this session | pictures_find: camera pictures and screens, by what was in them |
| A30 | Three privacy levels. | 🆕 New this session | any AI, local AI only, only me; checked against what each brain is sent |
| A31 | Specialist agents. | ✅ In Atlas, tested |  |
| A32 | A reviewer that checks before you see it. | ✅ In Atlas, tested |  |
| A33 | Debate for hard choices. | ✅ In Atlas, tested |  |
| A34 | Research in parallel. | 🆕 New this session | research pages read at the same time |
| A35 | Shared scratchpad. | 🆕 New this session | later steps read what earlier steps found |
| A36 | A manager for long missions. | ✅ In Atlas, tested |  |
| A37 | Speak the standard agent language (MCP). | ✅ In Atlas, tested | MCP |
| A38 | A different brain for each agent. | 🆕 New this session | Settings: a brain for each mission specialist (Automatic = strongest); private notes stay with the local AI |
| A39 | Each agent in its own sandbox. | ✗ Not for Atlas | Atlas's agents run no code of their own, only Atlas's tools, each asking first |
| A40 | See who's doing what. | 🆕 New this session | Home lists each mission at work: step, specialist, brain, budget left, and a Stop for each |
| A41 | A live snapshot of your computer. | ✅ In Atlas, tested | system status |
| A42 | App knowledge cards. | 🆕 New this session | Cards for 14 common apps (shortcuts, where things are, traps) given to the operator; app_tips looks one up |
| A43 | Predict, then confirm. | 🆕 New this session | each step's check is given to it; the end check confirms with evidence |
| A44 | Undo for anything reversible. | ✅ In Atlas, tested |  |
| A45 | Knows what changed today. | 🆕 New this session | Today so far on Home, from the activity log |
| A46 | "When this happens, do that." | 🆕 New this session | triggers: when a watch changes, a mission ends, a reminder is due or a file arrives (see A160) |
| A47 | "Summarise this" | 🆕 New this session |  |
| A48 | Run untrusted scripts in a sandbox. | 🆕 New this session | sandbox_run in Windows Sandbox (built; check on your device: docs/device-checklist.md) |
| A49 | Knows its hardware. | ✅ In Atlas, tested |  |
| A50 | Practise risky flows on a test PC first. | ✗ Not for Atlas |  |
| A51 | Combine the screen's structure with vision. | ✅ In Atlas, tested |  |
| A52 | Numbered-box clicking. | 🆕 New this session | numbered controls from UI Automation, pressed by number |
| A53 | Built-in text reading (OCR). | 🆕 New this session | ocr_read with the Windows text recogniser: rows rebuilt, receipt totals; a real receipt read on Windows in CI |
| A54 | Knows when you're at the desk (off by default). | 🆕 New this session | presence from keyboard/mouse idle time, no camera (built; check on your device: docs/device-checklist.md) |
| A55 | Hand gestures. | ✗ Not for Atlas |  |
| A56 | Only your voice can approve. | 🆕 New this session | approve by voice with an on-screen code; not voice biometrics (built; check on your device: docs/device-checklist.md) |
| A57 | Hears household sounds you care about. | ✗ Not for Atlas |  |
| A58 | Reads receipts, forms and handwriting. | 🆕 New this session | form_read: fields from a receipt, form or handwriting via the vision AI; saved only on request, which asks |
| A59 | Understands video clips. | 🆕 New this session | video_understand: six frames across the clip on one sheet for the vision AI, plus offline speech on Windows |
| A60 | Clean audio in noisy rooms. | 🆕 New this session | ffmpeg cleanup before transcription; raw mic for recordings (built; check on your device: docs/device-checklist.md) |
| A61 | Full two-way voice, like a phone call. | 🆕 New this session | Two-way voice: streamed answers spoken sentence by sentence, barge-in, hands-free turns (the browser's speech recognition; offline Whisper with the speech pillar) |
| A62 | Answers that start in under a second. | 🆕 New this session | Answers stream: the brain and tools shown at once, text as it arrives, speech from the first sentence; checked answer replaces it |
| A63 | Doesn't cut you off mid-thought. | 🆕 New this session | waits for 1.6 s of silence |
| A64 | Small acknowledgements (optional). | 🆕 New this session | optional spoken On it |
| A65 | Instant voice commands for control. | 🆕 New this session | instant commands, no AI asked |
| A66 | A different voice for each agent. | 🆕 New this session | script_read gives each character its own voice |
| A67 | Remembers earlier calls. | ✅ In Atlas, tested |  |
| A68 | JARVIS in meetings. | 🆕 New this session | meeting_join + existing meeting_notes (built; check on your device: docs/device-checklist.md) |
| A69 | More expressive speech. | 🆕 New this session | Audiobooks and scripts read with SSML: pauses, livelier dialogue and questions, louder exclamations, stressed words |
| A70 | Voice shortcuts with no thinking delay. | 🆕 New this session | instant commands, no AI asked |
| A71 | One quiet-hours rule for everything. | 🆕 New this session | quiet hours |
| A72 | Morning suggestions, waiting silently. | 🆕 New this session | rule-based suggestions wait on Home, with an Ask Atlas button |
| A73 | Guesses your next step. | 🆕 New this session | next-step buttons under answers, never done by themselves |
| A74 | Deadline guardian. | 🆕 New this session | deadline guardian on Home, from goals' dates |
| A75 | Spots routines worth automating. | 🆕 New this session | repeated requests become a workflow offer |
| A76 | Brings up the right notes at the right time. | 🆕 New this session | before an event, the memories that match it, on Home |
| A77 | Weekly review on request. | 🆕 New this session |  |
| A78 | PC health in one daytime message. | ✅ In Atlas, tested |  |
| A79 | Follow-ups you asked for. | ✅ In Atlas, tested |  |
| A80 | A proactivity dial. | 🆕 New this session | quiet, normal or eager in Settings |
| A81 | Offline brain with Ollama. | ✅ In Atlas, tested | Ollama |
| A82 | Offline speech-to-text. | 🆕 New this session | Windows recogniser, offline; real check in CI heard every word |
| A83 | Offline voice. | ✅ In Atlas, tested |  |
| A84 | Local or cloud, chosen per request. | ✅ In Atlas, tested |  |
| A85 | Offline memory search. | ✅ In Atlas, tested |  |
| A86 | Offline screen vision. | 🆕 New this session | a local model that can see |
| A87 | Offline knowledge library. | 🆕 New this session | library_save keeps whole articles; lookups kept too; works offline |
| A88 | Use your graphics card. | 🆕 New this session | gpu_status: card, memory, model on GPU, what fits (built; check on your device: docs/device-checklist.md) |
| A89 | Swap models without restarting. | ✅ In Atlas, tested |  |
| A90 | Private mode switch. | 🆕 New this session | private conversation: nothing kept or remembered |
| A91 | Tool forge. | ✗ Not for Atlas | Atlas never runs code an AI wrote; MCP servers add tools instead |
| A92 | Turn any web API into tools. | 🆕 New this session | api_add: an OpenAPI (JSON) description becomes one tool per endpoint; key protected; every call asks; tested on a real local API |
| A93 | Script library. | ✗ Not for Atlas | Atlas never runs scripts an AI wrote; saved workflows replay missions instead |
| A94 | Plug in existing MCP tools. | ✅ In Atlas, tested |  |
| A95 | Tools that document themselves. | ✅ In Atlas, tested |  |
| A96 | Tool report card. | ✅ In Atlas, tested |  |
| A97 | Combined tools. | 🆕 New this session | Combined tools: screen_text (screenshot + OCR) and receipt_scan (OCR + shop, date, total), offline |
| A98 | Tool contracts. | 🆕 New this session | saved files, events, memories and contacts are looked for after each tool |
| A99 | Predictable tool output. | 🆕 New this session | Tools declare an output shape; checked on every run (shapes.py) |
| A100 | Safety tiers for tools. | ✅ In Atlas, tested |  |
| A101 | Deep research mode. | ✅ In Atlas, tested |  |
| A102 | Rank sources by quality. | 🆕 New this session |  |
| A103 | Two-source rule. | 🆕 New this session |  |
| A104 | Research is remembered. | 🆕 New this session | research reports kept in the offline library |
| A105 | Paper reader. | ✅ In Atlas, tested |  |
| A106 | Data analyst. | 🆕 New this session | data_analyse: Atlas's own arithmetic, sums by a column |
| A107 | Watchlists. | ✅ In Atlas, tested |  |
| A108 | Business research templates. | 🆕 New this session | research templates: competitors, swot, market, pricing, suppliers, customers |
| A109 | Citations in any style. | 🆕 New this session |  |
| A110 | Long-report writer. | ✅ In Atlas, tested |  |
| A111 | "Watch me do this." | 🆕 New this session | watch_me_start/stop: names only, never typing (built; check on your device: docs/device-checklist.md) |
| A112 | Turn a demonstration into a reusable skill. | 🆕 New this session | skill_from_demo: Atlas's real steps (activity log) generalised into a skill with {blanks}; saving asks |
| A113 | Learn when you take over. | 🆕 New this session | lesson saved when you take over (built; check on your device: docs/device-checklist.md) |
| A114 | Ask once, remember forever. | ✅ In Atlas, tested |  |
| A115 | Write in your style. | 🆕 New this session | style measured by Atlas, then written to |
| A116 | Learns your best hours. | 🆕 New this session | best hours in the weekly review |
| A117 | Uses keyboard shortcuts. | ✅ In Atlas, tested |  |
| A118 | Teach mode. | 🆕 New this session | Teach me talk style |
| A119 | Share and back up skills. | 🆕 New this session | skill_export / skill_import: workflows as .atlas-skill.json files; imports checked and shown as untrusted |
| A120 | Weekly skill check-up. | 🆕 New this session | self-checks weekly when idle; regressions alert |
| A121 | Check every action landed. | ✅ In Atlas, tested |  |
| A122 | Wait for the app, not the clock. | ✅ In Atlas, tested |  |
| A123 | Find buttons even after they're renamed. | 🆕 New this session | Controls remembered by automation ID, kind, place and name, so a renamed button is still found; nothing alike is never guessed |
| A124 | Never type into the wrong window. | ✅ In Atlas, tested |  |
| A125 | Pauses the moment you touch the mouse. | 🆕 New this session | stops when you move the mouse (built; check on your device: docs/device-checklist.md) |
| A126 | Works on multiple monitors and scaled displays. | 🆕 New this session | Per-monitor scaling awareness at start; layouts use the window's own monitor or the one named; monitors listed |
| A127 | Precise browser control. | 🆕 New this session | Atlas's own Edge/Chrome profile driven over DevTools: read pages, click by words, fill by label; tested with real Chromium and Edge |
| A128 | Handles common pop-ups by asking you. | 🆕 New this session | popups_list reads message and buttons; pressing asks; real message box in CI |
| A129 | Recovery playbook for frozen apps. | 🆕 New this session | apps_not_responding, app_end (asks, close first); checked on Windows in CI |
| A130 | Replay what it did. | ✅ In Atlas, tested |  |
| A131 | A written rulebook. | ✅ In Atlas, tested |  |
| A132 | Tripwires. | 🆕 New this session |  |
| A133 | An independent watchdog. | 🆕 New this session | A separate watchdog process reads the activity log and stops everything on runaway behaviour; the AI cannot end it |
| A134 | Only the tools a job needs. | ✅ In Atlas, tested |  |
| A135 | Autonomy by category. | 🆕 New this session | only read-only public lookups, one by one; everything else always asks |
| A136 | Attack tests before every release. | ✅ In Atlas, tested | prompt-injection tests |
| A137 | Explain before high-risk actions. | ✅ In Atlas, tested |  |
| A138 | No hidden self-installs. | ✅ In Atlas, tested |  |
| A139 | Exportable record. | 🆕 New this session | export |
| A140 | A stop button that always works. | 🆕 New this session | Stop everything |
| A141 | Your personal benchmark. | ✅ In Atlas, tested |  |
| A142 | Computer-use benchmark. | ✅ In Atlas, tested |  |
| A143 | Memory recall test. | 🆕 New this session | in the self-benchmark: 10 old facts under 150 newer ones |
| A144 | Speed tracking. | ✅ In Atlas, tested |  |
| A145 | Cost per task. | 🆕 New this session | per task: chats and each mission, in Settings |
| A146 | No release that scores worse. | 🆕 New this session | every capability must name a real test; floors on capabilities and ideas |
| A147 | Compare against public benchmarks. | 🆕 New this session | GSM8K and BFCL samples, run with the real local brain in CI (benchmark_check.py) |
| A148 | Thumbs up or down on answers. | 🆕 New this session |  |
| A149 | Why things fail. | ✅ In Atlas, tested |  |
| A150 | Test a new brain before switching. | 🆕 New this session | Settings, Test this brain: 3 checks, switches nothing |
| A151 | Smart home. | 🆕 New this session | Home Assistant: devices and switching; locks and scripts left out |
| A152 | Music control. | 🆕 New this session | media keys: play, next, volume, mute |
| A153 | GitHub. | 🆕 New this session | GitHub with a fine-grained token (protected): repos, issues, PRs, releases; open issues and comment (asks every time) |
| A154 | Cloud files. | 🆕 New this session | Atlas's folder can live in OneDrive, Dropbox or Google Drive |
| A155 | Chat with JARVIS on Telegram. | 🆕 New this session | your own bot, paired by code; no refuses, yes only for lookups |
| A156 | Contacts. | ✅ In Atlas, tested |  |
| A157 | Weather and travel. | 🆕 New this session | weather with backups |
| A158 | Notes apps. | 🆕 New this session | Notes app folder in Settings (an Obsidian vault or any Markdown folder): search, read, add; never replaces (atlas/vault.py) |
| A159 | Social media drafts. | 🆕 New this session | social_drafts: limits checked by Atlas, never posted |
| A160 | Triggers from other services. | 🆕 New this session | triggers: watch, mission, reminder, inbox; steps still ask |
| A161 | Continuity engine for your universe. | 🆕 New this session | story_check: rules, not the AI; checks new chapters too |
| A162 | Script to animatic. | 💲 Paid: not without your OK | a picture per shot needs an image model: a paid service or a strong graphics card |
| A163 | A cast of character voices. | 🆕 New this session | script_read: a voice per character |
| A164 | Audiobook production. | 🆕 New this session | audiobook_make: Windows voices, a file per chapter |
| A165 | Music under narration. | 🆕 New this session | A music bed under a narration, lowered under the voice and faded in and out, offline (atlas/mixing.py) |
| A166 | Video editor agent. | 🆕 New this session | Missions have an editor specialist with only the video, audio and caption tools; it edits copies and checks each step |
| A167 | Consistent illustration style for kids' books. | 💲 Paid: not without your OK | needs an image model: a paid service or a strong graphics card |
| A168 | Translation and dubbing. | 🆕 New this session | translate_doc: translated by the AI brain, saved; audio:true reads it with a Windows voice for that language |
| A169 | An honest creative critic. | 🆕 New this session | critique: told not to flatter, quotes, line notes |
| A170 | Launch kit for each release. | 🆕 New this session | launch_kit: blurb, email, press note, posts, checklist |
| A171 | Use the cheapest brain that works. | ✅ In Atlas, tested |  |
| A172 | Answer cache. | 🆕 New this session | lookups reused for 10 minutes; a copy for offline |
| A173 | Shorter prompts. | 🆕 New this session | Tool lists cut from 48,000 to about 6,000 characters a message (tools_find adds any other); long chats keep a summary |
| A174 | Background work at idle times. | 🆕 New this session | the tidy-up waits for 30 idle minutes |
| A175 | Free-tier guard. | 🆕 New this session | a brain over its limit rests; a daily answer limit for Groq |
| A176 | Start likely lookups early. | 🆕 New this session | Weather and exchange-rate lookups start while the AI reads the message (trusted lookups only, never offline) |
| A177 | Run independent tools at once. | 🆕 New this session |  |
| A178 | Starts in under 3 seconds. | 🆕 New this session | Timed on every Windows build: 2.6 s from launch to first answer (fails at 3 s); slow work waits until Atlas answers |
| A179 | Low memory use. | ✅ In Atlas, tested |  |
| A180 | Spending cap. | 🆕 New this session | a daily token cap for the paid brains |
| A181 | Event bus. | 🆕 New this session | the activity log is the event bus |
| A182 | Missions that survive restarts. | ✅ In Atlas, tested |  |
| A183 | Several machines, one JARVIS. | 🆕 New this session | peer_pair/peer_ask with pinned certificate (built; check on your device: docs/device-checklist.md) |
| A184 | Always-on home base. | 🆕 New this session | systemd service + docs/home-base.md (built; check on your device: docs/device-checklist.md) |
| A185 | Stable plugin interface. | ✅ In Atlas, tested |  |
| A186 | Settings that upgrade safely. | ✅ In Atlas, tested |  |
| A187 | Trace every mission end to end. | ✅ In Atlas, tested |  |
| A188 | Hot and cold storage. | 🆕 New this session | conversations over 90 days compressed, still searched |
| A189 | Ready for Mac and Linux later. | 🆕 New this session | Windows-only parts mapped in docs/platforms.md; every tool runs on Linux in CI without crashing |
| A190 | Disaster recovery. | 🆕 New this session | daily backups, export |
| A191 | "Why did you do that?" | ✅ In Atlas, tested |  |
| A192 | Teaching mode. | 🆕 New this session | Teach me talk style |
| A193 | Personality settings. | ✅ In Atlas, tested |  |
| A194 | Honest pushback. | 🆕 New this session |  |
| A195 | Goals board. | 🆕 New this session |  |
| A196 | A trust ladder. | 🆕 New this session | offers after 5 yeses and no no; only you decide |
| A197 | "While you were away" | 🆕 New this session | on Home |
| A198 | Guest mode. | 🆕 New this session |  |
| A199 | Clear about its limits. | ✅ In Atlas, tested | the Capabilities page |
| A200 | Yearly roadmap review. | 🆕 New this session | yearly_review |
