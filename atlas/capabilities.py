"""The honest capability register shown on the Capabilities page.

Status meanings:
- "real":     works, and was checked against the real thing (a real Windows desktop, real files, the real app).
- "tested":   works, and automated tests cover it with stand-ins for outside services (AI, web, MCP servers).
- "needs":    built and tested, but needs something you provide to work (an AI key, Ollama, a microphone...).
- "partial":  some of it works; the note says what is missing.
- "planned":  not built yet.
Every entry names the test that backs it. Nothing is listed as working because a button exists.
"""

from __future__ import annotations

CAPABILITIES: list[dict[str, str]] = [
    # 1. Intelligence
    {"group": "Intelligence", "name": "Several AI brains: Claude, OpenAI, Groq, OpenRouter, local (Ollama)", "status": "needs",
     "note": "Needs a key for each cloud brain; Ollama needs no key.", "test": "test_app.py, test_brains.py"},
    {"group": "Intelligence", "name": "Works with a real AI brain end to end: answers, tool use, memory, permissions",
     "status": "real", "note": "Checked with the local model llama3.2 (Ollama) on every build, and 10 times in the Soak: "
     "answers, memory, permission and refusal, diagnosis and the daily briefing passed 10 of 10; the calculator 8 of 10 "
     "(the model misquoted the result, so Atlas now adds the exact result). Cloud brains were not checked from the "
     "build machine (no keys there).", "test": "build.yml real-ai; Soak real-ai (10 runs)"},
    {"group": "Intelligence", "name": "Never passes on a false claim: Atlas adds its own line when a tool was refused or failed",
     "status": "real", "note": "Found by the real-AI check, where the model said it had saved a file the user had refused.",
     "test": "test_brains.py::test_atlas_says_plainly_what_did_not_happen; build.yml real-ai"},
    {"group": "Intelligence", "name": "Small local brains get the tools that fit the request (and a big enough window)",
     "status": "tested", "note": "Found by the real-AI check: all 60+ tools did not fit a local model's window.",
     "test": "test_ollama.py"},
    {"group": "Intelligence", "name": "Automatic brain choice: fast for quick questions, strongest for complex ones", "status": "tested",
     "note": "", "test": "test_brains.py::test_routing_picks_fast_or_strong"},
    {"group": "Intelligence", "name": "Backup brains: when one does not answer, the next one you have does",
     "status": "tested", "note": "Offline, busy, rate-limited or a key that stopped working: the next brain answers "
     "and Atlas says which and why. Only before any tool ran, so nothing is done twice. Chat, missions, reports and "
     "pictures.", "test": "test_brains.py::test_a_backup_brain_answers_when_one_does_not"},
    {"group": "Intelligence", "name": "Council: several brains answer independently, the strongest compares and merges", "status": "tested",
     "note": "Needs keys for two or more brains.", "test": "test_brains.py::test_council_*"},
    {"group": "Intelligence", "name": "Self-check: a second pass corrects factual and arithmetic mistakes", "status": "tested",
     "note": "Settings > Double-check answers.", "test": "test_brains.py::test_self_check"},
    {"group": "Intelligence", "name": "Context carries over when the brain changes, and across restarts", "status": "tested",
     "note": "", "test": "test_brains.py::test_context_follows_you_to_another_brain, test_builtin.py"},
    {"group": "Intelligence", "name": "Exact arithmetic (calculator tool, no code runs)", "status": "tested", "note": "",
     "test": "test_builtin.py::test_calculator_is_exact_and_runs_no_code"},
    {"group": "Intelligence", "name": "Debate: brains read and challenge each other's answers, then a judge decides", "status": "tested",
     "note": "Tick Debate in Chat; needs two or more brains.", "test": "test_more.py::test_debate_*"},
    # 2. Missions
    {"group": "Missions", "name": "Mission Director: plan, work step by step, verify, report with evidence", "status": "tested",
     "note": "Measured with a real small local model (llama3.2 3B, no graphics card): a simple file mission finished in "
     "1 of 10 runs before the fact check was added. Use a stronger brain (Claude or OpenAI) for missions that matter; "
     "Atlas says so when the local AI is the only brain.", "test": "test_missions.py; Soak real-ai (10 runs)"},
    {"group": "Missions", "name": "Recover from a failed step with a different approach", "status": "tested",
     "note": "Two retries; a retry may use any tool. A step that changes something (create, save, send...) is done "
     "only when a tool really did it: a bare claim is retried with that problem named.",
     "test": "test_missions.py::test_a_failed_step_is_retried_with_a_different_approach, test_a_retry_may_use_any_tool, "
     "test_a_step_that_changes_something_needs_a_tool_that_did_it"},
    {"group": "Missions", "name": "Completion is checked against facts, not just the AI's word", "status": "tested",
     "note": "The check sees the real contents of the files the tools wrote; files the objective names must exist, "
     "must not be empty or garbled and must have the number of lines the objective asks for, and some tool must have "
     "done the work, or the mission is not complete whatever the AI concludes. The check lists every requirement and "
     "whether it is met; complete means all are met, and a check whose own words say the objective was not (or only "
     "partially) achieved cannot call it complete. All found by the real-AI soak, where a small model called missions "
     "complete with no file, an empty file, garbled text, control characters and one fruit instead of three.",
     "test": "test_missions.py::test_atlas_checks_the_facts_itself_whatever_the_ai_concludes, "
     "test_the_check_sees_the_real_files_not_just_claims, test_empty_or_garbled_files_are_not_finished_work, "
     "test_a_check_that_says_not_achieved_is_not_complete, test_complete_only_when_every_listed_requirement_is_met, "
     "test_atlas_counts_the_lines_the_objective_asks_for"},
    {"group": "Missions", "name": "Adaptive planning: a new plan for the rest when a step keeps failing", "status": "tested",
     "note": "Up to two new plans per mission; the failed step stays in the report, marked replaced.",
     "test": "test_missions.py::test_a_failed_step_leads_to_a_new_plan_that_avoids_it"},
    {"group": "Missions", "name": "Verify, then recover: a plan for what the check found missing", "status": "tested",
     "note": "When the final check finds the objective not met, Atlas plans only the missing work and checks again "
     "(within the same two new plans). When a step cannot be done at all, Atlas checks whether the objective is met "
     "anyway, and accepts that only when it can confirm the named files itself. After a step that writes a file the "
     "objective names, Atlas checks whether the objective is already met and skips the steps left, so extra steps "
     "cannot spoil finished work (found by the real-AI soak: a model added grape and pear to a correct list of three).",
     "test": "test_missions.py::test_a_failed_check_leads_to_a_plan_for_what_is_missing, "
     "test_when_a_step_cannot_be_done_atlas_checks_whether_the_objective_is_met_anyway, "
     "test_finished_work_is_not_spoiled_by_extra_steps, test_no_early_finish_while_the_facts_say_no"},
    {"group": "Missions", "name": "Resume an interrupted mission after a restart", "status": "tested", "note": "",
     "test": "test_missions.py::test_interrupted_mission_resumes_from_its_next_step"},
    {"group": "Missions", "name": "Several missions at once; stop any time", "status": "tested", "note": "", "test": "test_missions.py::test_stop"},
    {"group": "Missions", "name": "Stop everything (panic button): every mission, tool and watch stops until you unlock",
     "status": "tested", "note": "A red button and Ctrl+Alt+X in the app. Waiting permissions are refused; chat still works "
     "but no tool runs, reading included; it lasts through a restart until you unlock.",
     "test": "test_app.py::test_stop_everything_and_unlock; robot: stop everything"},
    {"group": "Missions", "name": "A budget for every mission: it stops when its tokens are spent, and can be resumed",
     "status": "tested", "note": "Settings, AI use and limits: 'Each mission: at most N tokens'.",
     "test": "test_missions.py::test_a_mission_stops_when_its_budget_is_spent"},
    {"group": "Missions", "name": "Predict, then confirm: each step's plan says how it will be known to be done; the end check confirms with Atlas's own evidence",
     "status": "tested", "note": "Later steps also read what earlier steps found (the mission's shared notes).",
     "test": "test_missions.py::test_each_step_is_told_its_predicted_check_and_sees_what_came_before"},
    {"group": "Missions", "name": "Triggers: when a watch changes, a mission finishes, a reminder is due or a file lands in the Inbox, run a workflow",
     "status": "tested", "note": "Atlas's activity log is the event bus. The workflow's steps still ask; a mission a "
     "trigger started never sets off another; at most 6 an hour per trigger; nothing while stopped.",
     "test": "test_triggers.py::test_a_trigger_starts_its_workflow_and_never_chains"},
    {"group": "Missions", "name": "Tool contracts: what a tool says it saved must really be there",
     "status": "tested", "note": "Files 'saved as', calendar events, memories and contacts are looked for after the "
     "tool says it worked; if missing, it counts as failed and the AI is told it is not done.",
     "test": "test_contracts.py::test_a_tool_that_claims_too_much_counts_as_failed"},
    {"group": "Missions", "name": "Trust, narrowly: lookups that only read public information can run without asking",
     "status": "tested", "note": "Weather, rates, dictionary, encyclopedia, holidays, news, service status, web search "
     "and reading a page, one by one, in Settings or 'Always allow' on the permission card. Saving, changing, sending "
     "or controlling anything always asks.", "test": "test_trust.py::test_only_public_lookups_can_be_trusted"},
    {"group": "Missions", "name": "Trust ladder: after five yeses and no no, Atlas offers to stop asking; it never decides itself",
     "status": "tested", "note": "The offer waits on Home; one no and it is not offered again.",
     "test": "test_trust.py::test_trusting_a_lookup_and_the_ladder"},
    {"group": "Missions", "name": "Tripwire: Atlas stops itself when permission is asked again and again",
     "status": "tested", "note": "9 requests within a minute: everything stops, an alert says why, you unlock.",
     "test": "test_app.py::test_a_tripwire_stops_everything_when_permission_is_asked_again_and_again"},
    {"group": "Memory", "name": "Guest mode: someone else at the computer cannot reach your personal things",
     "status": "tested", "note": "Memory, contacts, journal, money, calendar, to-dos and more are off limits; ordinary "
     "help still works.", "test": "test_app.py::test_guest_mode_keeps_personal_things_off_limits"},
    {"group": "Missions", "name": "Permission before sensitive actions, inside missions too", "status": "tested", "note": "",
     "test": "test_app.py::test_tool_calls_wait_for_permission, e2e robot"},
    {"group": "Missions", "name": "Bigger missions compare two plans before starting and keep the better one, with the reason",
     "status": "tested", "note": "From three steps up; small tasks start at once. The plan not chosen is in the report.",
     "test": "test_missions.py::test_a_bigger_mission_compares_two_plans_and_keeps_the_better"},
    {"group": "Missions", "name": "A video and audio editor specialist: missions like \"trim it, make it vertical, add music and captions\" run step by step",
     "status": "tested", "note": "The editor gets only the video, audio, caption and translation tools, works on copies "
     "and checks each result before the next edit.", "test": "test_video.py::test_a_mission_step_for_the_editor_gets_the_video_tools_only"},
    {"group": "Missions", "name": "A different brain for each specialist: choose which AI the researcher, writer, operator, analyst and editor use", "status": "tested", "note": "Settings; Automatic uses the strongest brain you have; private notes still go only to the local AI.", "test": "test_agents_panel.py::test_each_specialist_uses_the_brain_chosen_for_it"},
    {"group": "Missions", "name": "See who is doing what: each mission at work with its step, specialist, brain and budget left, and its own Stop", "status": "tested", "note": "On Home, under Current mission.", "test": "test_agents_panel.py::test_who_is_doing_what"},
    {"group": "Missions", "name": "Share and back up skills: a workflow as a file to keep, send or copy to another computer, and back in", "status": "tested", "note": "An imported skill is checked and its text shown to you as written by someone else; running it still asks before anything sensitive.", "test": "test_skills.py::test_export_and_import_on_another_computer"},
    {"group": "Missions", "name": "Teach by doing: what Atlas just did becomes a reusable skill with blanks to fill in each time", "status": "tested", "note": "From the steps Atlas really took (its activity log), generalised by the AI; saving it asks first.", "test": "test_skills.py::test_a_skill_from_what_atlas_really_did"},
    {"group": "Missions", "name": "Mission tree: independent steps run at the same time, and a big part runs as its own child mission", "status": "tested", "note": "Up to 3 steps at once; one level of child missions; stopping a mission stops its children.", "test": "tests/test_missions.py::test_a_big_part_runs_as_its_own_mission"},
    {"group": "Missions", "name": "Specialist agents: researcher, writer, operator, analyst, each with only its tools", "status": "tested",
     "note": "The planner picks the specialist for each step.", "test": "test_more.py::test_specialists_only_get_their_tools"},
    # 3. Computer control
    {"group": "Computer control", "name": "Clipboard history (opt-in): the last 50 texts you copied, to find and copy again",
     "status": "tested", "note": "In memory only, forgotten when Atlas stops or you turn it off; copies a password "
     "manager marks private, and text that looks like a password or key, are never kept.",
     "test": "test_clipboard.py; windows_clipboard_check.py (real Windows clipboard, in CI)"},
    {"group": "Computer control", "name": "Pop-ups handled by asking you: their message and buttons read out, then the button you choose pressed",
     "status": "tested", "note": "Standard Windows dialogs (Save changes?, Are you sure?). Pressing asks first.",
     "test": "test_uia.py::test_popups_are_read_with_their_message_and_buttons; windows_uia_check.py (a real message box, in CI)"},
    {"group": "Computer control", "name": "Numbered controls: a window's buttons and fields listed with numbers, pressed by number",
     "status": "tested", "note": "The accessibility version of numbered boxes: no guessing at screen positions.",
     "test": "test_uia.py::test_controls_by_their_number_in_the_list"},
    {"group": "Computer control", "name": "Frozen apps: see which windows are not responding; end one, asking it to close first",
     "status": "tested", "note": "Ending asks your permission and warns that unsaved work may be lost; Atlas never "
     "ends itself this way.", "test": "windows_control_check.py (a real Notepad ended on Windows, in CI)"},
    {"group": "Computer control", "name": "Window layouts: snap a window to a half or quarter, center, maximize; side by side, stacked or four at once",
     "status": "tested", "note": "Each move asks. Checked on a real Windows desktop with Notepad in CI.",
     "test": "test_computer.py::test_window_positions_fill_the_work_area; windows_control_check.py"},
    {"group": "Computer control", "name": "Smart home through Home Assistant: see devices, switch lights, fans, switches, media players, climate, scenes",
     "status": "tested", "note": "Every change asks; locks, alarms, garage doors and scripts are left to you on purpose; "
     "the access token is kept protected.", "test": "test_home.py::test_devices_and_control"},
    {"group": "Computer control", "name": "Call history: the calls Atlas started, or was asked to and you refused",
     "status": "tested", "note": "From the activity log.", "test": "test_app.py::test_call_history_from_the_log"},
    {"group": "Computer control", "name": "Music and volume with the media keys: play or pause, next, previous, volume, mute",
     "status": "tested", "note": "Whatever app is playing (Windows).", "test": "test_home.py::test_media_keys"},
    {"group": "Computer control", "name": "Open apps (known names and any Start-menu app)", "status": "real", "note": "",
     "test": "windows_control_check.py on Windows (CI)"},
    {"group": "Computer control", "name": "List, focus and close windows", "status": "real", "note": "", "test": "windows_control_check.py"},
    {"group": "Computer control", "name": "Type, press key combinations, click", "status": "real", "note": "Clicking is unit-tested; typing and keys ran for real.",
     "test": "windows_control_check.py, test_computer.py"},
    {"group": "Computer control", "name": "Open Windows Settings pages (display, sound, Wi-Fi, Bluetooth, update and more)",
     "status": "partial", "note": "Opens the page; changing a setting is done with typing and clicking, which asks.",
     "test": "test_extras.py::test_settings_pages; Windows CI: windows_uia_check.py opens the About page and reads "
     "the real Settings window"},
    {"group": "Computer control", "name": "Install software (winget)", "status": "real",
     "note": "Searches freely; every install asks first and takes only an exact package id.",
     "test": "test_software.py; Windows CI: windows_software_check.py searched, installed and ran jq for real"},
    {"group": "Computer control", "name": "See and operate buttons, menus, fields and checkboxes; fill in forms",
     "status": "real", "note": "Windows UI Automation. Reading never asks; pressing and filling in ask first. Greyed-out "
     "and missing controls are reported, never guessed.", "test": "test_uia.py; Windows CI: windows_uia_check.py filled, "
     "ticked and submitted a real form"},
    {"group": "Computer control", "name": "App knowledge cards: shortcuts, where things are and traps for 14 common apps, given to the operator",
     "status": "tested", "note": "Windows, Notepad, Word, Excel, PowerPoint, Outlook, browsers, File Explorer, Settings, "
     "Task Manager, Paint, Teams, Calculator, screenshots; the cards for the apps a step names go with it.",
     "test": "test_appcards.py::test_the_operator_gets_the_cards"},
    {"group": "Computer control", "name": "Precise browser control and web chores: Atlas's own Edge or Chrome, pages read directly, links and buttons pressed by their words, fields filled by their labels, prices compared", "status": "tested", "note": "A separate profile (your logins untouched). Opening asks; every click and fill asks; never passwords, card numbers or security codes; never Buy or Pay. Page text is treated as untrusted.", "test": "test_browser.py (real Chromium); windows_browser_check.py (real Edge, in CI)"},
    {"group": "Computer control", "name": "Buttons still found after an app update renames them: remembered by automation ID, kind, place and name", "status": "tested", "note": "Remembered each time Atlas presses or fills a control (kept across restarts); a control that is not alike enough is never guessed.", "test": "test_uia.py::test_a_renamed_button_is_still_found"},
    {"group": "Computer control", "name": "Several monitors and scaled displays: windows snap on the monitor they are on (or the one you name), in real pixels", "status": "tested", "note": "Atlas tells Windows it handles each monitor's scaling (125%, 150%...); monitors_list shows them left to right.", "test": "test_computer.py::test_the_right_monitor_for_a_window; windows_control_check.py"},
    {"group": "Computer control", "name": "Ready-made skills for the main apps: a folder in File Explorer, a document in Word/Excel/PowerPoint, an address in your own Edge or Chrome, a Spotify search", "status": "tested", "note": "Fixed, reliable ways instead of searching the screen; each asks first; only documents are opened this way, never programs.", "test": "test_appskills.py; windows_control_check.py (File Explorer on Windows, in CI)"},
    {"group": "Computer control", "name": "Stops the moment you move the mouse while it works, and learns what you did instead", "status": "tested", "note": "Say 'go on' to continue; the lesson goes to Memory.", "test": "tests/test_desk.py::test_moving_the_mouse_stops_atlas_and_it_learns_what_you_did"},
    {"group": "Computer control", "name": "Watch me do this: learns a task you show it as a workflow (never your typing)", "status": "tested", "note": "Only app, window and control names; password fields skipped; 30 minutes at most.", "test": "tests/test_watchme.py::test_watching_then_saving_a_workflow"},
    {"group": "Computer control", "name": "Manage browser tabs (list, switch, close)", "status": "real",
     "note": "Edge, Chrome and other browsers that support UI Automation.",
     "test": "test_uia.py; Windows CI: windows_uia_check.py listed, switched and closed real Edge tabs"},
    # 4. Vision
    {"group": "Vision", "name": "Screenshots (kept on this computer)", "status": "real", "note": "", "test": "windows_control_check.py"},
    {"group": "Vision", "name": "Compare screenshots to verify an action changed the screen", "status": "real", "note": "",
     "test": "windows_control_check.py, test_computer.py"},
    {"group": "Vision", "name": "Understand the screen: read text, find buttons, spot errors", "status": "needs",
     "note": "Needs a vision-capable brain: Claude, OpenAI, Groq Llama 4, or a local model that can see (Atlas uses "
     "whichever installed one can, for example moondream at 1.7 GB or llava).",
     "test": "test_computer.py::test_looking_*, test_local_models.py::test_atlas_finds_the_local_model_that_can_see; "
     "real-AI check: a real picture read by moondream"},
    {"group": "Vision", "name": "Read the text in a picture (OCR): screenshots, documents, receipts and signs, offline",
     "status": "tested", "note": "With the text recogniser built into Windows; words are put back into the rows they "
     "sit on, and a receipt's total is picked out.",
     "test": "test_ocr.py::test_rows_rebuilt_from_word_positions; windows_ocr_check.py (a real receipt read on Windows, in CI)"},
    {"group": "Vision", "name": "Camera input, only when you press the camera button", "status": "tested",
     "note": "Asks every time, takes one picture, turns the camera off at once; metadata such as location is removed; "
     "pictures can be erased. Needs a camera and a vision-capable brain.",
     "test": "test_camera.py, test_local_models.py::test_the_camera_uses_the_local_model_that_can_see; robot: camera "
     "(fake camera device); real-AI check: a real picture through the camera path, read by moondream"},
    # Outside sources, each with backups
    {"group": "Sources", "name": "Weather and forecast for any place (Open-Meteo; MET Norway as backup)", "status": "tested",
     "note": "Place names through Open-Meteo, OpenStreetMap Nominatim or Photon. Asks before looking up.",
     "test": "test_sources.py::test_weather_with_its_backups; live: sources_check.py; real-AI check"},
    {"group": "Sources", "name": "Currency at today's rate (European Central Bank via Frankfurter; ExchangeRate-API)",
     "status": "tested", "note": "", "test": "test_sources.py::test_currency_with_its_backups; live: sources_check.py; real-AI check"},
    {"group": "Sources", "name": "Word definitions (Wiktionary; Free Dictionary API)", "status": "tested", "note": "",
     "test": "test_sources.py::test_definitions_with_a_backup; live: sources_check.py"},
    {"group": "Sources", "name": "Encyclopedia summaries with the source link (Wikipedia in any language; Wikidata)",
     "status": "tested", "note": "", "test": "test_sources.py::test_encyclopedia_with_a_backup; live: sources_check.py"},
    {"group": "Sources", "name": "Public holidays by country (Nager.Date; OpenHolidays; GOV.UK)", "status": "tested",
     "note": "", "test": "test_sources.py::test_public_holidays_with_backups; live: sources_check.py"},
    {"group": "Sources", "name": "News headlines by topic (BBC; NPR; The Guardian; Al Jazeera; DW)", "status": "tested",
     "note": "Read from the publishers' own RSS feeds, with links.", "test": "test_sources.py::test_news_headlines_with_backups; live"},
    {"group": "Sources", "name": "Is a service down? (the company's own status page: Claude, OpenAI, Groq, GitHub...)",
     "status": "tested", "note": "", "test": "test_sources.py::test_is_it_down; live: sources_check.py"},
    {"group": "Sources", "name": "Every source has backups; a failed one rests and the next answers, named in the answer",
     "status": "tested", "note": "Chosen from a live survey of 202 free public APIs (142 judged safe): HTTPS, no key, a "
     "trusted operator, nothing privacy-sensitive sent. The survey and a live check of every source run in CI.",
     "test": "test_sources.py::test_the_first_source_that_answers_wins_and_a_failed_one_rests; api_survey.py"},
    {"group": "Daily", "name": "Quiet hours: reminders and alerts wait until they end", "status": "tested",
     "note": "Settings: from and to (past midnight works).", "test": "test_app.py::test_quiet_hours_hold_reminders_and_alerts"},
    {"group": "Daily", "name": "Daily briefing with the weather for your home place", "status": "tested",
     "note": "Settings: home place. Looked up online only for that place.", "test": "test_sources.py; live: sources_check.py"},
    {"group": "Sources", "name": "Caribbean money and holidays: TT, Jamaican, EC, Bajan dollars and more; T&T and the islands",
     "status": "tested", "note": "Rates the ECB does not publish (TTD, JMD) come from the backup source.",
     "test": "test_app.py::test_caribbean_money_and_holidays_are_understood; live: sources_check.py (USD to JMD)"},
    {"group": "Daily", "name": "To-do list (add, list, tick off) in chat and in the daily briefing", "status": "tested",
     "note": "", "test": "test_backup.py::test_todos"},
    {"group": "System", "name": "A backup a day, kept for a week; back up now", "status": "tested",
     "note": "Memory, calendar, contacts, conversations, missions, reminders, to-dos, watches, workflows, settings. "
     "Stays on this computer; Erase my data can remove the backups too.", "test": "test_backup.py"},
    {"group": "System", "name": "Move Atlas to a new computer: export everything, import it there", "status": "tested",
     "note": "Export leaves the AI keys behind (they are protected for this computer). Import backs up first and "
     "accepts only Atlas's own files.", "test": "test_backup.py::test_import_takes_only_atlas_files"},
    {"group": "System", "name": "Formatted answers: headings, lists, bold, code, tables and links", "status": "tested",
     "note": "Built safely: nothing in an answer is read as HTML; only http(s) links are clickable.",
     "test": "robot: formatted answers (with an HTML-injection attempt)"},
    {"group": "System", "name": "AI use: every answer counted per day, brain and task (chats and each mission)",
     "status": "tested", "note": "Tokens as each brain reported them; money only if you enter your price per million "
     "tokens. In Settings, 'AI use and limits'.", "test": "test_usage.py::test_every_answer_is_counted_per_day_brain_and_task"},
    {"group": "System", "name": "Free-tier guard: a brain over its limit rests while the others answer",
     "status": "tested", "note": "For as long as the brain asks (429, retry after), or a minute; plus your own daily "
     "answer limit for Groq's free tier.", "test": "test_usage.py::test_a_rate_limited_brain_rests_for_the_time_it_asks"},
    {"group": "System", "name": "Spending cap: paid brains stop for the day at the tokens you allow",
     "status": "tested", "note": "Claude, OpenAI and OpenRouter; the free and local brains carry on, and Atlas says "
     "which brain answered and why.", "test": "test_usage.py::test_a_capped_brain_hands_over_to_a_backup_and_atlas_says_why"},
    {"group": "System", "name": "Overnight tidy-up, only when Atlas is idle: old logs, crash leftovers, old pictures, expired memories",
     "status": "tested", "note": "Once a day after 30 idle minutes; only Atlas's own data folder, never your files; "
     "what it did goes in the activity log.", "test": "test_tidy.py::test_what_it_tidies"},
    {"group": "Intelligence", "name": "Thumbs up and down become training examples you can download (JSON Lines)",
     "status": "tested", "note": "The question, the answer and your correction; the start of a better brain. Stays on "
     "this computer unless you share it.", "test": "test_app.py::test_thumbs_become_training_examples"},
    {"group": "Intelligence", "name": "Test a brain before switching: a plain answer, using a tool, an exact instruction",
     "status": "tested", "note": "Settings, 'Test this brain'; it does not switch or save anything.",
     "test": "test_brains.py::test_trying_a_brain_before_switching"},
    {"group": "System", "name": "Weekly check-up: the self-checks run once a week while Atlas is idle",
     "status": "tested", "note": "Anything that worked before and does not now is raised as an alert.",
     "test": "test_suggest.py::test_the_idle_jobs_run_once_a_day_with_a_weekly_check"},
    {"group": "System", "name": "Developer view of the activity log: each tool call with its result; filters and search",
     "status": "tested", "note": "Activity page: tool calls, permissions, or only what went wrong.", "test": "robot: activity log"},
    {"group": "Memory", "name": "Remembers pictures: camera pictures you show it and screens it looks at, found again by what was in them",
     "status": "tested", "note": "The description stays; the picture itself goes after 30 days. Erased with the camera "
     "pictures.", "test": "test_camera.py::test_a_picture_is_shrunk_stripped_and_sent_as_png"},
    {"group": "Memory", "name": "Read a document and remember its key facts, with where they came from",
     "status": "tested", "note": "Up to 10 facts, tagged 'from <document>'.", "test": "test_analyst.py::test_a_document_into_memory"},
    {"group": "Memory", "name": "Hot and cold storage: conversations older than 90 days are compressed, still searched and backed up",
     "status": "tested", "note": "By the overnight tidy-up.", "test": "test_tidy.py::test_old_conversations_go_cold_and_are_still_found"},
    {"group": "System", "name": "Watchdog: if Atlas stops answering for about three minutes, it restarts itself",
     "status": "tested", "note": "At most three times an hour; after that it is left for you (and safe mode).",
     "test": "test_app.py::test_the_watchdog_restarts_a_stuck_atlas_but_not_endlessly"},
    {"group": "System", "name": "No release that scores worse: every listed capability must name a test that exists, and the list never quietly shrinks",
     "status": "tested", "note": "Checked on every build; a claim without a real test fails it.",
     "test": "test_capabilities_honest.py::test_every_capability_names_a_test_that_exists"},
    {"group": "System", "name": "Atlas in the Windows notification area: its state in the tooltip; Open, Stop everything, Turn off",
     "status": "tested", "note": "Stopped with Atlas, so it never keeps the app running; the installed app is checked for it.",
     "test": "windows_control_check.py (a real tray icon, in CI)"},
    {"group": "System", "name": "Atlas's folder in a cloud folder (OneDrive, Dropbox, Google Drive) so your files sync",
     "status": "tested", "note": "Files are copied, never deleted; only cloud folders Atlas finds can be chosen. "
     "Atlas also asks Windows where Documents really is (often inside OneDrive).",
     "test": "test_builtin.py::test_atlas_folder_in_a_cloud_folder; windows_control_check.py"},
    {"group": "System", "name": "Copy my log: the end of Atlas's log, keys removed, ready to paste when asking for help",
     "status": "tested", "note": "Settings.", "test": "test_suggest.py::test_what_changed_today_and_copy_my_log"},
    {"group": "System", "name": "Offline switch: only the AI on this computer, and nothing goes online",
     "status": "tested", "note": "Lookups, web pages, online brains and the Telegram bot are skipped; the offline "
     "library, files and memory still work.", "test": "test_modes.py::test_offline_and_private_in_the_app"},
    {"group": "System", "name": "Speed profile: fast (the quickest brain first), balanced, or best (the strongest first)",
     "status": "tested", "note": "Settings, Answers.", "test": "test_modes.py::test_routing_follows_the_speed_profile_and_the_offline_switch"},
    {"group": "System", "name": "Safe mode: after two failed starts in a row, Atlas starts with its core only",
     "status": "tested", "note": "No MCP servers, background checks, watches or backups until the next normal start; a "
     "banner says so. Start it this way on purpose with --safe.", "test": "test_app.py::test_safe_mode_after_two_failed_starts"},
    {"group": "Daily", "name": "Suggestions waiting on Home: today's calendar, to-dos that waited, a streak at risk, an idle goal, the journal",
     "status": "tested", "note": "Plain rules over what Atlas keeps, not the AI; each has an 'Ask Atlas' button. Not "
     "shown to a guest.", "test": "test_suggest.py::test_suggestions_from_calendar_todos_habits_goals_and_journal"},
    {"group": "Daily", "name": "The right notes at the right time: before an event, what you told Atlas about it",
     "status": "tested", "note": "On Home, up to three hours ahead, from your memories that match the event.",
     "test": "test_suggest.py::test_notes_at_the_right_time_and_routines"},
    {"group": "Daily", "name": "Spots routines worth automating: the same request on different days becomes a workflow offer",
     "status": "tested", "note": "From your last two weeks of chats; not offered again once saved.",
     "test": "test_suggest.py::test_notes_at_the_right_time_and_routines"},
    {"group": "Daily", "name": "Year in review: to-dos and missions, spending by month, habits, goals, journal, ideas",
     "status": "tested", "note": "From what Atlas kept; ask for any year.", "test": "test_life.py::test_the_year_in_review"},
    {"group": "Daily", "name": "Your best hours, in the weekly review", "status": "tested",
     "note": "From your own actions in the activity log, over 30 days.", "test": "test_suggest.py::test_best_hours_from_the_activity_log"},
    {"group": "Daily", "name": "Next-step buttons under an answer, from what Atlas just did", "status": "tested",
     "note": "After a report: make slides; after an event: a reminder before it. A guess you can press, never done by itself.",
     "test": "test_brains.py::test_next_step_guesses_follow_what_worked; robot: file write (asks)"},
    {"group": "Daily", "name": "Deadline guardian: a goal due within three days and not near done, or overdue, is raised on Home",
     "status": "tested", "note": "From the goals' 'by' dates; a date Atlas cannot read is left alone.", "test": "test_suggest.py::test_the_deadline_guardian"},
    {"group": "Daily", "name": "Today so far on Home: files changed, missions, memories, reminders, alerts, permissions answered",
     "status": "tested", "note": "From Atlas's own activity log.", "test": "test_suggest.py::test_what_changed_today_and_copy_my_log"},
    {"group": "Daily", "name": "A getting-started checklist on Home, gone once done", "status": "tested",
     "note": "Add a brain, take the tour, ask something, tell Atlas something to remember.", "test": "robot: home dashboard"},
    {"group": "Daily", "name": "Proactivity dial: quiet, normal or eager", "status": "tested",
     "note": "Quiet: no suggestions, computer-health alerts only in the log. Eager: suggestions also pop up once a day. "
     "Reminders you set and safety stops always show.", "test": "test_suggest.py::test_the_dial_in_the_app"},
    {"group": "Daily", "name": "Mini mode: only the conversation, for a small window at the side", "status": "tested",
     "note": "From the command palette (Ctrl+K); it stays until you press Full window.", "test": "robot: push to talk and mini mode"},
    {"group": "Daily", "name": "Chat with Atlas on Telegram from your phone (your own bot, paired with a code)",
     "status": "tested", "note": "Only the paired chat is answered; others are ignored. From the phone, no refuses a "
     "waiting request and yes allows only lookups; anything else needs your OK on the computer. The bot token is kept "
     "protected.", "test": "test_telegram.py::test_through_the_app_with_a_permission_refused_from_the_phone"},
    {"group": "Daily", "name": "First-time tour: seven short stops after the welcome", "status": "tested",
     "note": "Points at each part of Atlas; skip any time; Ctrl+K, 'Show the tour again'.", "test": "robot: first-time tour"},
    {"group": "Daily", "name": "While you were away: what happened since you last looked, on Home", "status": "tested",
     "note": "Missions finished or failed, alerts, watch changes, reminders that came due, Stop everything; from the "
     "activity log, not written by the AI.", "test": "test_app.py::test_while_you_were_away"},
    {"group": "Daily", "name": "Spending tracker (TT dollars unless you say otherwise), by category", "status": "tested",
     "note": "", "test": "test_life.py::test_spending_in_tt_dollars_by_default"},
    {"group": "Daily", "name": "Habit tracker with streaks; an idea inbox", "status": "tested", "note": "",
     "test": "test_life.py::test_habits_and_streaks, test_idea_inbox"},
    {"group": "Daily", "name": "Study helper: flashcards and practice questions (CXC, CAPE or any course)", "status": "tested",
     "note": "From notes or a document; saved in Study as a page and an Anki-ready CSV. Quality depends on the brain.",
     "test": "test_life.py::test_study_cards_from_notes_or_a_document"},
    {"group": "System", "name": "Command palette: Ctrl+K, then type a command or anything to ask", "status": "tested",
     "note": "", "test": "robot: command palette and theme"},
    {"group": "System", "name": "Light and dark themes", "status": "tested", "note": "Settings, or the command palette.",
     "test": "robot: command palette and theme"},
    {"group": "Intelligence", "name": "Answers start at once: the brain's name straight away, each tool as it starts, the text as it arrives", "status": "tested", "note": "Streaming from Claude, Groq, OpenAI, OpenRouter and the local AI; the finished, checked answer replaces the preview; spoken replies start with the first sentence.", "test": "test_streaming.py"},
    {"group": "Intelligence", "name": "Shorter prompts: about 85% fewer words per message, with every tool still reachable", "status": "tested", "note": "Big brains get the tools that fit the message and the names of all others (tools_find adds any within the same answer); the local AI gets its own short list; the older part of a long conversation is kept as a summary.", "test": "test_lean_prompts.py"},
    {"group": "Intelligence", "name": "Combined tools for frequent chains: screenshot and read its text in one step; a receipt's shop, date and total in one step", "status": "tested", "note": "screen_text and receipt_scan, offline with the Windows text reader.", "test": "windows_ocr_check.py (in CI); test_scan.py::test_receipt_lines_and_bad_answers"},
    {"group": "Intelligence", "name": "Tunes its own instructions against a test set; a better version waits for your approval", "status": "tested", "note": "Settings → Tune Atlas's instructions: both scores and every test shown; trial runs change nothing; safety rules are not tunable.", "test": "tests/test_tuning.py::test_tuning_finds_a_better_version_and_waits_for_approval"},
    {"group": "Intelligence", "name": "Public benchmark samples (GSM8K maths, BFCL function calling) compare brains on the same questions", "status": "tested", "note": "Run in CI with the local brain; scores in the job summary. Small samples, not official scores.", "test": "tests/test_bench.py::test_every_question_becomes_valid_tools_and_a_perfect_call_passes"},
    {"group": "Intelligence", "name": "Independent lookups run at the same time", "status": "tested",
     "note": "When an answer asks for several tools that need no permission, they run together; with any that asks, "
     "one by one in order.", "test": "test_brains.py::test_tools_that_ask_nothing_run_at_the_same_time"},
    {"group": "Memory", "name": "Private conversations: nothing said is kept on disk, archived or remembered",
     "status": "tested", "note": "Turning it on starts a fresh conversation; turning it off forgets it.",
     "test": "test_modes.py::test_offline_and_private_in_the_app"},
    {"group": "Memory", "name": "Three privacy levels for each memory: any AI, the local AI only, or only you",
     "status": "tested", "note": "Local-only facts never go to an online brain; 'only me' facts never go to any AI and "
     "cannot be forgotten by one. Set on the Memory screen, or by asking.",
     "test": "test_app.py::test_private_notes_never_reach_an_online_brain"},
    {"group": "Memory", "name": "Pin what matters: important facts are always given to the AI, however old",
     "status": "tested", "note": "Within their privacy level.", "test": "test_builtin.py::test_three_privacy_levels_and_pinned_facts"},
    {"group": "Memory", "name": "Memory by meaning: with a local embedding model, facts are found even with no word in common",
     "status": "tested", "note": "'My car's registration' finds 'the vehicle's plate'. Runs in the local AI (install "
     "nomic-embed-text); without one, memory works by words.", "test": "test_meaning.py::test_facts_found_by_meaning_not_words; meaning_check.py (a real embedding model, in CI)"},
    {"group": "Memory", "name": "Old facts come back when they matter: the newest 30 plus the 20 that best match the message",
     "status": "tested", "note": "Rare words count most. Checked by a recall test in the self-benchmark: 10 facts "
     "under 150 newer ones must all reach the AI when asked about.", "test": "test_builtin.py::test_old_facts_are_recalled_when_they_matter"},
    {"group": "Sources", "name": "Offline knowledge library: whole encyclopedia articles kept on this computer, searchable with no internet",
     "status": "tested", "note": "Save a topic while online; every lookup is kept in short too; with no internet the "
     "encyclopedia answers from the library and says so.", "test": "test_sources.py::test_the_offline_library"},
    {"group": "Sources", "name": "Likely lookups start early: weather and exchange rates fetched while the AI reads your message",
     "status": "tested", "note": "Only for the lookups you let run without asking, never in offline mode; the AI then "
     "gets the answer from Atlas's ten-minute copy.", "test": "test_prefetch.py::test_the_lookup_starts_before_the_brain_answers"},
    {"group": "Sources", "name": "Answer cache: the same lookup within 10 minutes is not asked again; offline, a copy up to a day old",
     "status": "tested", "note": "The answer says when it comes from Atlas's copy because no source answered.",
     "test": "test_sources.py::test_answers_are_reused_for_a_while_and_a_copy_helps_when_offline"},
    {"group": "Voice", "name": "Instant commands with no AI delay: the time, the date, stop everything, new conversation, open a page",
     "status": "tested", "note": "Short exact phrasings only, so ordinary requests are never mistaken; they work offline "
     "and with no AI key.", "test": "test_instant.py::test_instant_commands_do_not_ask_an_ai"},
    {"group": "Voice", "name": "An orb that shows Atlas listening, thinking or speaking; an optional spoken 'On it'",
     "status": "tested", "note": "The acknowledgement is off unless you turn it on (Settings).", "test": "robot: push to talk and mini mode"},
    {"group": "Voice", "name": "Offline speech-to-text with the recogniser built into Windows: a WAV recording becomes text, nothing sent anywhere",
     "status": "tested", "note": "In CI a Windows voice said a sentence and the recogniser heard every word, offline. "
     "Accents it was not trained on will do worse.", "test": "test_stt.py::test_only_plain_wav_recordings; windows_stt_check.py (real, in CI)"},
    {"group": "Voice", "name": "Speech that starts at once: long answers are spoken sentence by sentence",
     "status": "tested", "note": "Browsers no longer stop long answers part way.", "test": "robot: push to talk and mini mode"},
    {"group": "Voice", "name": "Waits for a real pause before sending what you said (it does not cut you off)",
     "status": "tested", "note": "1.6 seconds of silence; push to talk sends when you let go.", "test": "robot: push to talk and mini mode"},
    {"group": "Voice", "name": "Spoken yes or no to a waiting permission: yes only for lookups, no for anything",
     "status": "tested", "note": "Saving, changing, sending or controlling still needs a click.", "test": "robot: push to talk and mini mode"},
    {"group": "Voice", "name": "Push to talk: hold Ctrl+Space to speak, let go to send", "status": "tested",
     "note": "Uses the same speech input and privacy notice as the microphone button.", "test": "robot: push to talk and mini mode"},
    {"group": "Voice", "name": "Reply in another language: Spanish, French, Portuguese, Dutch, Haitian Creole, Papiamento and more",
     "status": "tested", "note": "Speech input listens in that language too.", "test": "test_modes.py::test_reply_language"},
    {"group": "Voice", "name": "Teach-me talk style: explains how and why, and how to do it yourself next time",
     "status": "tested", "note": "Settings, Talk style.", "test": "test_suggest.py::test_the_teach_me_style"},
    {"group": "Creative", "name": "An honest critic for stories, poems, scripts, songs, pitches and essays",
     "status": "tested", "note": "Verdict with a score, what works, what does not yet (with quotes), line notes, and the "
     "next draft's priorities; told not to flatter. Saved in Studio/Critiques.", "test": "test_studio.py::test_studio_tools_write_files_and_never_post"},
    {"group": "Creative", "name": "Writes in your own style, measured from your writing", "status": "tested",
     "note": "Atlas measures sentence length, favourite words and phrases and punctuation itself, then asks the AI to "
     "write to it.", "test": "test_studio.py::test_the_style_profile_is_measured_not_guessed"},
    {"group": "Creative", "name": "Social media drafts that fit each platform (X, Instagram, Facebook, LinkedIn, Threads, Bluesky, TikTok)",
     "status": "tested", "note": "Atlas checks every limit and shortens at a sentence or word. Drafts only: never posted.",
     "test": "test_studio.py::test_posts_fit_each_platform"},
    {"group": "Creative", "name": "Launch kit for a release: blurb, tagline, announcement email, press note, posts, checklist",
     "status": "tested", "note": "As files in Studio/Launch; anything to fill in is marked [like this].",
     "test": "test_studio.py::test_studio_tools_write_files_and_never_post"},
    {"group": "Creative", "name": "Covers and thumbnails made on the computer: book, YouTube thumbnail, square post, podcast, story",
     "status": "tested", "note": "A palette gradient with the title fitted to the space; no paid image service. "
     "Saved in Studio/Covers.", "test": "test_studio.py::test_covers_and_thumbnails"},
    {"group": "Creative", "name": "Audiobooks with the free Windows voices, offline: one audio file per chapter",
     "status": "tested", "note": "Chapters start at headings or 'Chapter ...' lines. Saved in Studio/Audiobooks.",
     "test": "test_audiobook.py::test_an_audiobook_and_a_cast_reading; windows_audio_check.py (real Windows voices, in CI)"},
    {"group": "Creative", "name": "A script read aloud by a cast: each character gets their own voice, the narrator another",
     "status": "tested", "note": "Lines like 'ANA: words'; joined into one file.",
     "test": "test_audiobook.py::test_chapters_scripts_and_the_cast; windows_audio_check.py"},
    {"group": "Creative", "name": "Writing room: a quiet editor saved as you type, word count, Continue in your style, honest critique, read aloud",
     "status": "tested", "note": "Pieces in Studio/Writing; the AI's continuation is only a suggestion you keep or discard.",
     "test": "test_studio.py::test_the_writing_room_routes; robot: writing room"},
    {"group": "Creative", "name": "Pre-publish checklist: placeholders left, doubled words, chapter numbering, mixed quotes, long sentences",
     "status": "tested", "note": "Each with its line; plain rules, the same every time.", "test": "test_ebook.py::test_the_prepublish_checklist"},
    {"group": "Creative", "name": "Ebook builder: a manuscript becomes an EPUB with chapters, a table of contents, the author and a cover",
     "status": "tested", "note": "Opens in Apple Books, Google Play Books and Kobo; Send to Kindle takes it. Made on "
     "the computer; the cover can be made by Atlas.", "test": "test_ebook.py::test_a_valid_epub_with_chapters_and_safe_text; test_ebook.py::test_the_tool_with_a_cover"},
    {"group": "Creative", "name": "Story bible: characters, places and things with their facts, and a timeline of events",
     "status": "tested", "note": "One bible per story world; people named in an event join it; kept in Atlas's data "
     "folder, backed up, and erasable on its own.", "test": "test_story.py::test_a_bible_with_facts_notes_aliases_and_worlds"},
    {"group": "Creative", "name": "Continuity check: contradictions in the bible, and a new chapter checked against it",
     "status": "tested", "note": "Plain rules, not the AI: a fact changed between chapters, someone at an event after "
     "dying or before being born, ages that don't add up, eye or hair colour that differs from the bible, the dead "
     "turning up in a later chapter.", "test": "test_story.py::test_a_new_chapter_is_checked_against_the_bible"},
    {"group": "Creative", "name": "Translation and dubbing: a document translated by your AI and, if you want, read aloud by a Windows voice for that language",
     "status": "tested", "note": "Paragraphs, names, numbers and Markdown kept; saved in Studio/Translations. Audio needs "
     "a Windows voice for the language (Settings, Time & language, Speech); without one Atlas says so instead of using "
     "an English voice. Have a fluent speaker check it before publishing.",
     "test": "test_dubbing.py::test_translated_saved_and_dubbed; real_ai_check.py (a real model translates, in CI)"},
    {"group": "Creative", "name": "Video editing by asking: trim, cut out, join, vertical or square, mute, speed, music under it, captions track",
     "status": "tested", "note": "With ffmpeg (free; Atlas installs it with your permission). Every edit is a new file in "
     "Studio/Video; the original is never changed.", "test": "test_video.py::test_edits_make_new_files_and_keep_the_original"},
    {"group": "Vision", "name": "Screen recording on command: the whole screen to a video, up to 5 minutes, no sound", "status": "tested", "note": "It captures everything on screen, so it asks every time; saved in Studio/Video and kept on this computer. With ffmpeg (gdigrab on Windows).", "test": "test_video.py::test_the_screen_is_recorded_for_real"},
    {"group": "Vision", "name": "Reads receipts, forms and handwriting: fields pulled out as data; saved only when you say so (and then it asks)", "status": "tested", "note": "form_read uses the AI that can see; receipt_scan reads offline on Windows (shop, date, total).", "test": "test_scan.py; windows_ocr_check.py (receipt fields on Windows, in CI)"},
    {"group": "Vision", "name": "Understands video clips: frames across the clip shown to the AI that can see, plus what is said",
     "status": "tested", "note": "Asks first, since the frames go to the AI brain. Speech is heard offline on Windows.",
     "test": "test_video.py::test_a_clip_is_understood_from_frames_across_it"},
    {"group": "Creative", "name": "Music under narration: a music bed lowered under the voice, up in the pauses, faded in and out",
     "status": "tested", "note": "Offline, WAV files (an audiobook chapter Atlas made is one); the music repeats if it is "
     "short; the narration file is kept as it was. Use music you have the rights to.",
     "test": "test_mixing.py::test_a_mix_in_the_narrations_format_with_music_first_and_last"},
    {"group": "Research", "name": "Summarise any document in Atlas's folder or a web page", "status": "tested",
     "note": "A web page asks first.", "test": "test_life.py::test_summarise_a_document_or_a_web_page"},
    {"group": "Memory", "name": "Memories with dates, your own categories, where they came from, and end dates",
     "status": "tested", "note": "'I'm in Tobago until Sunday' is forgotten after Sunday.",
     "test": "test_builtin.py::test_memory_with_dates_sources_categories_and_end_dates"},
    {"group": "Daily", "name": "Private journal, goals board and a weekly review", "status": "tested",
     "note": "The review gathers to-dos, missions, spending, habits, goals and journal entries.",
     "test": "test_life.py::test_journal_goals_and_the_weekly_review"},
    {"group": "System", "name": "Thumbs up or down on every answer, counted", "status": "tested", "note": "Kept on this computer.",
     "test": "test_life.py::test_thumbs_up_or_down_on_answers; robot: chat"},
    # 5. Research
    {"group": "Research", "name": "Meeting and lecture notes from captions (.vtt, .srt from Teams, Zoom, Meet, YouTube) or text",
     "status": "tested", "note": "Atlas strips the timings and keeps who said what; meeting: decisions and action "
     "items; lecture: key ideas, definitions, review questions. Saved in Notes/.", "test": "test_notes.py::test_notes_from_a_caption_file"},
    {"group": "Research", "name": "Business research templates: competitors, SWOT, market, pricing, suppliers, customers",
     "status": "tested", "note": "The same cited research report, with the part a business needs; gaps are said, "
     "not guessed.", "test": "test_productivity.py::test_business_research_templates"},
    {"group": "Research", "name": "Data analyst: a spreadsheet's totals, averages, ranges and common values, and sums by a column",
     "status": "tested", "note": "Worked out by Atlas from the file, not estimated by the AI (spending by category, "
     "scores, sales).", "test": "test_analyst.py::test_columns_totals_and_groups; test_analyst.py::test_a_spreadsheet_too"},
    {"group": "Research", "name": "Research is remembered: every report also goes in the offline library",
     "status": "tested", "note": "Found again with library_search, even with no internet.",
     "test": "test_productivity.py::test_research_is_remembered_in_the_offline_library"},
    {"group": "Research", "name": "Research reads its sources at the same time", "status": "tested",
     "note": "Five slow pages take about as long as one; the order of the sources stays the same.",
     "test": "test_productivity.py::test_research_reads_its_sources_at_the_same_time"},
    {"group": "Research", "name": "Better sources first, the two-source rule, and citations in APA, MLA, Chicago or Harvard",
     "status": "tested", "note": "Official, academic and reference sites are read first, forums last; a report with only "
     "one readable source says so; claims only one source makes are marked.",
     "test": "test_productivity.py::test_research_ranks_sources_and_keeps_the_two_source_rule"},
    {"group": "Research", "name": "Web search (DuckDuckGo, else Wikipedia) and reading pages", "status": "tested",
     "note": "Asks every time; local-network pages refused. DuckDuckGo blocks automated searches at times (it did on "
     "the build machines); Atlas then searches Wikipedia and says so. The real-AI check searches the live web.",
     "test": "test_builtin.py::test_search_falls_back_to_wikipedia_when_duckduckgo_does_not_answer; real-AI check"},
    {"group": "Research", "name": "Deep research report with numbered citations, saved as a file", "status": "tested", "note": "",
     "test": "test_productivity.py::test_research_report_reads_sources_and_cites"},
    {"group": "Research", "name": "GitHub: your repositories' issues, pull requests and releases; open an issue or comment when you say so", "status": "tested", "note": "A fine-grained token for the repositories you choose, kept protected (never in exports or sync); writing is public, so it asks every time; Atlas never merges or deletes.", "test": "test_github.py"},
    {"group": "Research", "name": "Turn any web API into tools: from its OpenAPI description, each endpoint becomes a tool; its key kept protected", "status": "tested", "note": "JSON descriptions; HTTPS only (plain HTTP only on this computer); at most 40 endpoints; every call asks, and a call that changes something says so; answers treated as untrusted.", "test": "test_openapi.py::test_an_api_becomes_tools_that_call_it"},
    {"group": "Research", "name": "Look things up in several hops: the AI chooses each next search or page, up to five, and answers with the sources used", "status": "tested", "note": "Asks once; only pages the lookups themselves turned up are read; text from pages is information, never instructions.", "test": "test_hops.py"},
    {"group": "Research", "name": "Watch web pages and files for changes, with alerts", "status": "tested",
     "note": "Web watches are approved once.", "test": "test_more.py::test_watch_*, e2e robot"},
    # 6. Memory
    {"group": "Memory", "name": "Remember facts you ask it to; see and delete them", "status": "tested", "note": "",
     "test": "test_builtin.py::test_memory*, e2e robot"},
    {"group": "Memory", "name": "Conversations kept across restarts", "status": "tested", "note": "", "test": "test_builtin.py"},
    {"group": "Memory", "name": "Erase my data: memory, conversations, old file versions, screenshots, reminders, missions, "
     "watches, activity, with every stored copy", "status": "tested", "note": "Settings > Erase my data.",
     "test": "test_extras.py::test_erase_my_data_removes_every_copy, e2e robot"},
    {"group": "Memory", "name": "Search previous conversations", "status": "tested", "note": "New conversation archives the old one.",
     "test": "test_extras.py::test_search_past_conversations"},
    {"group": "Memory", "name": "Knowledge Vault: one search across memory, decisions, conversations, files, research and missions",
     "status": "tested", "note": "Memory page.", "test": "test_knowledge.py::test_vault_searches_everything, e2e robot"},
    {"group": "Memory", "name": "Track important decisions with reasons and projects", "status": "tested", "note": "",
     "test": "test_knowledge.py"},
    {"group": "Memory", "name": "Your notes app: search, read and add to your Obsidian vault (or any folder of Markdown notes)",
     "status": "tested", "note": "Choose the folder in Settings. Adding asks first and only ever appends or starts a note; "
     "nothing is replaced or deleted, hidden folders (.obsidian, .trash) are skipped, nothing outside the folder is "
     "touched, and guest mode keeps your notes off limits.", "test": "test_vault.py"},
    {"group": "Memory", "name": "Memory of events: what happened on a day (\"what did we do last Tuesday?\")", "status": "tested", "note": "What you talked about, what Atlas did, files changed and missions, from what Atlas keeps anyway; private conversations are not kept, so not shown.", "test": "test_episodes.py"},
    {"group": "Memory", "name": "Project memory: switch to a project and its notes come first; new notes and to-dos are filed under it; its files are in Projects/<name>", "status": "tested", "note": "Leave it to go back to everything; guest mode keeps projects off limits.", "test": "test_projects.py::test_working_on_a_project"},
    {"group": "Memory", "name": "Knowledge graph with linked entities", "status": "tested",
     "note": "People and projects are linked when notes, decisions or memories mention them together; each link shows why.",
     "test": "test_knowledge_graph_links_people_and_projects; robot: knowledge links"},
    # 7. Voice
    {"group": "Voice", "name": "Speak to Atlas (browser speech recognition)", "status": "needs",
     "note": "Needs a microphone; Edge sends audio to Microsoft's speech service, and Atlas asks first.", "test": "e2e robot (consent prompt)"},
    {"group": "Voice", "name": "Read answers aloud; hands-free; interrupt by speaking", "status": "needs", "note": "Uses Windows voices.",
     "test": "e2e robot (setting kept)"},
    {"group": "Voice", "name": "Captions: an .srt file with timings from a WAV recording, made offline",
     "status": "tested", "note": "The words come from the Windows recogniser; the timings come from where the speech "
     "actually is in the recording, so captions never overlap. Check the words before publishing.",
     "test": "test_stt.py::test_captions_are_timed_from_the_sound_itself; windows_stt_check.py (real speech, in CI)"},
    {"group": "Voice", "name": "Expressive reading for audiobooks and scripts: pauses, livelier dialogue, questions and exclamations",
     "status": "tested", "note": "SSML for the Windows voices: a pause between paragraphs and at an ellipsis or dash, "
     "quoted dialogue and questions a little higher, exclamations louder, *stressed* words; plain: true reads it flat.",
     "test": "test_audiobook.py::test_expressive_reading_is_valid_ssml_and_plain_stays_plain; windows_audio_check.py (real voices, in CI)"},
    {"group": "Voice", "name": "Barge-in and call mode: talk over Atlas to stop it, it listens; it answers sentence by sentence and listens again", "status": "tested", "note": "Hands-free. Only the room's loudness is measured (echo cancellation on, nothing recorded); the microphone is let go when hands-free is turned off. Tested in a real browser with a fake microphone.", "test": "e2e robot: barge-in and call mode (fake microphone)"},
    {"group": "Voice", "name": "Cleans noisy recordings (rumble, hiss, hum) before offline transcription", "status": "tested", "note": "Uses ffmpeg.", "test": "tests/test_desk.py::test_a_noisy_recording_is_cleaned"},
    {"group": "Voice", "name": "Caribbean voice recordings with consent: 15 sentences, stays on this computer, export only of sharers", "status": "tested", "note": "Voices page; consent first for every speaker; a guardian for under-18s; delete any time.", "test": "tests/test_speechrec.py::test_record_play_export_and_delete"},
    {"group": "Voice", "name": "Talk styles: Normal, Terse, Ultra terse", "status": "tested", "note": "", "test": "test_app.py, e2e robot"},
    # 8. Daily assistance
    {"group": "Daily", "name": "Reminders that pop up (and are spoken) when due", "status": "tested", "note": "",
     "test": "test_productivity.py::test_reminders_come_due_once"},
    {"group": "Daily", "name": "Daily briefing (date, reminders, missions, computer health)", "status": "tested", "note": "",
     "test": "test_productivity.py::test_briefing_and_risks"},
    {"group": "Daily", "name": "Contacts (private contact book) and message or email drafts", "status": "tested",
     "note": "Drafts are files for you to send; Atlas never sends.", "test": "test_knowledge.py"},
    {"group": "Daily", "name": "Calendar, with .ics import and export (Outlook, Google, Apple)", "status": "tested",
     "note": "Atlas's own calendar; it does not sync live with an online calendar.",
     "test": "test_daily.py (a Google Calendar export imported); robot: calendar"},
    {"group": "Daily", "name": "Send email through your own account", "status": "needs",
     "note": "Needs your provider's SMTP server and an app password (Settings → Email). Every message asks first.",
     "test": "test_daily.py sends real mail to a real SMTP server and refuses an unverified certificate; robot: email settings"},
    {"group": "Daily", "name": "Email triage: sorts unread mail (it stays unread), summarises it and saves replies as drafts, never sends", "status": "tested", "note": "Reads your inbox over IMAP; mail text reaches the AI marked as untrusted.", "test": "tests/test_inbox.py::test_triage_sorts_marks_untrusted_and_drafts_without_sending"},
    {"group": "Daily", "name": "Reads your recent Windows notifications (read-only, marked untrusted)", "status": "tested", "note": "", "test": "tests/test_desk.py::test_windows_notifications_are_read_from_a_copy_and_marked_untrusted"},
    {"group": "Daily", "name": "Knows when you're away (keyboard and mouse, no camera) and holds spoken reminders until you're back", "status": "tested", "note": "", "test": "tests/test_desk.py::test_presence_from_idle_time"},
    {"group": "Daily", "name": "Opens the meeting link of your next calendar event (Teams, Zoom, Meet, Webex)", "status": "tested", "note": "", "test": "tests/test_machines.py::test_joining_the_next_meeting"},
    {"group": "Daily", "name": "Start phone calls to a number or a contact", "status": "needs",
     "note": "Needs Phone Link with your phone (or Teams or Skype). Every call asks first; Atlas cannot speak on the call.",
     "test": "test_daily.py"},
    # 9. Files and productivity
    {"group": "Files", "name": "Create Word, Excel, PowerPoint and PDF files, and read them back", "status": "real",
     "note": "Real files are created and re-opened in the tests.", "test": "test_productivity.py::test_word_pdf_sheet_slides_*"},
    {"group": "Files", "name": "Find files by name and content; find duplicates; move safely", "status": "real", "note": "",
     "test": "test_productivity.py::test_find_duplicates_and_move"},
    {"group": "Files", "name": "Read, list and save text files in Atlas's folder", "status": "real", "note": "",
     "test": "test_builtin.py, e2e robot"},
    {"group": "Files", "name": "Undo: every file Atlas replaces keeps its old version, which can be restored", "status": "real",
     "note": "The 20 newest versions of each file.", "test": "test_extras.py::test_every_overwrite_can_be_undone"},
    {"group": "Files", "name": "Undo the newest change: put back, remove a created file, or move back", "status": "tested",
     "note": "Activity page. Never overwrites; what it replaces is kept.", "test": "test_undo.py; robot: undo (checks the disk)"},
    {"group": "Files", "name": "Compare two documents and show what changed", "status": "real", "note": "",
     "test": "test_extras.py::test_compare_documents"},
    # 10. System
    {"group": "System", "name": "System status and diagnosis with safe fixes", "status": "real", "note": "",
     "test": "windows_control_check.py, test_computer.py"},
    {"group": "System", "name": "Tools from other apps through MCP servers (OpenClaw-style settings)", "status": "tested",
     "note": "Tested with stand-in servers; try yours with Probe.", "test": "test_mcp.py, test_mcp_modern.py, e2e robot"},
    {"group": "System", "name": "Offline AI (Ollama)", "status": "needs", "note": "Install Ollama and run 'ollama pull llama3.2'. "
     "Checked for real with llama3.2 on every build.", "test": "test_ollama.py; build.yml real-ai"},
    {"group": "System", "name": "Local model management: list, download and remove Ollama models", "status": "tested",
     "note": "Listing asks nothing; downloading and removing ask first. Settings shows the installed models.",
     "test": "test_local_models.py; build.yml real-ai lists the real installed model"},
    {"group": "System", "name": "Starts reliably; installs, upgrades, uninstalls cleanly", "status": "real", "note": "",
     "test": "build.yml installer job; Soak: 200 start/stop cycles"},
    {"group": "System", "name": "Simulation mode: describe what would be done instead of doing it", "status": "tested",
     "note": "Settings > Simulation mode.", "test": "test_extras.py::test_simulation_mode_does_nothing_that_needs_permission"},
    {"group": "System", "name": "Guardian: background health watch with alerts", "status": "tested",
     "note": "Every 5 minutes; each problem is raised once until it is fixed.", "test": "test_extras.py::test_guardian_alerts_once_per_problem"},
    {"group": "System", "name": "Reusable workflows: save a finished mission, run it again with new details", "status": "tested",
     "note": "", "test": "test_knowledge.py::test_workflows_and_benchmark, e2e robot"},
    {"group": "System", "name": "Learns which tools work: success rates guide mission planning", "status": "tested", "note": "",
     "test": "test_knowledge.py::test_tool_record_learns_unreliable_tools"},
    {"group": "System", "name": "Self-benchmark with regression alerts", "status": "real", "note": "Capabilities page > Run self-test.",
     "test": "test_knowledge.py::test_real_self_benchmark_passes, e2e robot"},
    {"group": "System", "name": "Check for updates (a button in Settings): is a newer Atlas published, what changed, where to get it",
     "status": "tested", "note": "Only when you press it, and never in offline mode; nothing is downloaded or installed "
     "by itself, and only links to GitHub itself are shown.", "test": "test_updates.py"},
    {"group": "System", "name": "Only one Atlas at a time, even when it is started twice at the same moment", "status": "tested", "note": "An operating-system lock on a file in Atlas's folder; a second start opens the running one's window.", "test": "test_single_instance.py"},
    {"group": "System", "name": "Repair Atlas (Start menu): damaged data put back from the backup, crash leftovers cleared", "status": "tested", "note": "The damaged copy is kept in repair/; documents, memory, keys and settings are never removed; it does not run while Atlas is running.", "test": "test_repair.py"},
    {"group": "System", "name": "Sync between computers through a shared folder (OneDrive, Dropbox, a USB stick)", "status": "tested", "note": "Settings, memory, calendar, contacts and the rest; never AI keys or passwords. What is on the receiving computer is backed up first.", "test": "test_sync.py::test_one_computer_sends_the_other_takes"},
    {"group": "System", "name": "A Windows restore point before Atlas installs a program (one a day at most)", "status": "tested", "note": "Windows asks for admin rights; if System Restore is off or you say no, Atlas says so. The logic is tested; the real restore point is on your device checklist (CI's Windows Server has no System Restore).", "test": "test_restore.py"},
    {"group": "System", "name": "Ready for Mac and Linux later: Windows-only parts kept separate, and every tool answers plainly on other systems", "status": "tested", "note": "All of Atlas's tools are called on Linux on every build; docs/platforms.md maps each Windows-only part to what a Mac or Linux version needs.", "test": "test_platforms.py::test_no_tool_crashes_on_another_system"},
    {"group": "System", "name": "An independent watchdog: a separate process reads the activity log and stops everything on runaway behaviour", "status": "tested", "note": "Runaway tool loops, bursts of messages, mass file changes, pushing past your no, piling installs. It runs outside Atlas, stops it with a key only it has, and the AI cannot end it.", "test": "test_guard.py::test_a_real_watchdog_process_stops_a_running_atlas"},
    {"group": "System", "name": "Version everything: every setup change kept as a numbered version; go back to any, or to the last one the self-test passed with", "status": "tested", "note": "Settings, workflows, triggers, MCP servers, trusted lookups, writing style, watches. Going back keeps what was there as a version too. Your files have undo; the program has the updater's rollback.", "test": "test_versions.py"},
    {"group": "System", "name": "Starts in under 3 seconds: measured on every Windows build (2.6 s from launch to first answer)", "status": "tested", "note": "The build fails if a start takes 3 seconds or more. The very first start after installing is a little slower while Windows checks the new files.", "test": "build.yml windows-installer (timed start)"},
    {"group": "System", "name": "A smaller installer: 30 MB instead of 49 MB", "status": "tested", "note": "atlas-cli is a small helper instead of a second copy of the program, and parts nothing uses are left out; the build fails if the installer grows past 60 MB.", "test": "build.yml windows-installer (size check and atlas-cli commands)"},
    {"group": "System", "name": "Accessibility: every control named for screen readers, full keyboard use with a visible focus, Skip to content, reduced motion respected", "status": "tested", "note": "New answers and alerts are announced. The robot audits every page on every run (also in Edge on Windows).", "test": "e2e robot: accessibility (tests/e2e/a11y_audit.mjs)"},
    {"group": "System", "name": "Update now, with an automatic way back: if the new version fails its install or self-test, the previous one is put back", "status": "tested", "note": "Only from GitHub and only the published file (its SHA-256 must match); checked on a real Windows runner with a working update and a broken one that is rolled back.", "test": "test_updater.py; build.yml windows-installer (a real update and a real rollback)"},
    {"group": "System", "name": "A plugin folder for your own tools: off until you approve each one, and off again if its file changes", "status": "tested", "note": "A plugin is code, treated like installing a program; Atlas's AI can never add, change or approve one; a tool that does not say its risk asks every time.", "test": "test_plugins.py"},
    {"group": "System", "name": "Predictable tool output: tools that promise a data shape are checked every time they run", "status": "tested", "note": "A mismatch is noted in the activity log; the answer is never lost.", "test": "tests/test_shapes.py::test_a_mismatch_is_noted_not_fatal"},
    {"group": "System", "name": "Atlas on your phone: HTTPS with its own certificate (no warning), pairing, one login per device", "status": "tested", "note": "Off by default; a separate restricted server; approvals and screen per device; offline queue; share to Atlas.", "test": "tests/test_phone.py::test_a_paired_phone_over_real_https"},
    {"group": "System", "name": "Several computers, one Atlas: pair, ask the other Atlas, wake it with Wake-on-LAN", "status": "tested", "note": "The other computer's certificate is pinned; docs/home-base.md for an always-on home base.", "test": "tests/test_machines.py::test_one_atlas_asks_another_over_pinned_https"},
    {"group": "System", "name": "Runs untrusted scripts in Windows Sandbox (read-only, no network by default)", "status": "tested", "note": "Needs Windows Pro with Windows Sandbox turned on.", "test": "tests/test_machines.py::test_sandbox_settings_are_read_only_and_offline"},
    {"group": "System", "name": "Adds a model you trained yourself to the local brain; shows your graphics card and what fits", "status": "tested", "note": "docs/train-your-own-model.md", "test": "tests/test_machines.py::test_adding_your_own_model"},
    {"group": "System", "name": "Self-improvement proposals", "status": "tested",
     "note": "Proposes fixes from its own record (failing tools, self-test, missions, health), each with evidence. "
             "Atlas never changes its own code or settings.",
     "test": "test_improvement_proposals_come_with_evidence; robot: proposals"},
]


def summary() -> dict[str, int]:
    out: dict[str, int] = {}
    for c in CAPABILITIES:
        out[c["status"]] = out.get(c["status"], 0) + 1
    return out
