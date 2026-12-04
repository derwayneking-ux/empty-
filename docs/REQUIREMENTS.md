# Requirements matrix

The honest state of every required test scenario. Statuses follow the feature register
(`core/atlas_core/status.py`, shown on the **System** page):

- **tested**: an automated test exercises the real code path and passes in CI.
- **partial**: some of the scenario is tested; the missing part is named.
- **not_started**: belongs to a later stage.

"Real" means real code against a real system where we have one: a real X display with AT-SPI and
GTK apps, real Chromium against a local web site, a real SQLite database. The language model is
replaced by a scripted test double so that runs are deterministic; provider adapters are tested
separately against mocked HTTP and have not been verified against the live services.

## The 15 required scenarios

| # | Scenario | Status | Where |
|---|---|---|---|
| 1 | Voice command | partial | TTS endpoint tested (`test_api.py::test_tts_and_meta_endpoints`). Speech-to-text is implemented but has no automated test yet. Streaming voice is stage 5. |
| 2 | Open an application | tested | `test_desktop_linux.py::test_open_application_and_observe` (real GTK app, AT-SPI). |
| 3 | Navigate a browser | tested | `test_browser.py::test_navigate_read_and_follow_links` (real Chromium). |
| 4 | Search for a local file | tested | `test_tools.py::test_write_read_list_search`. |
| 5 | Create and save a document | tested | `test_desktop_linux.py::test_create_save_and_verify_document` (real GTK save dialog; the saved file is read back). |
| 6 | Read and summarise a PDF | tested | fs_read extracts PDF and .docx text (tests/test_documents.py). |
| 7 | Multi-step task | tested | `test_engine.py::test_deep_run_plans_uses_tools_and_verifies`, `test_computer.py::test_engine_runs_verified_computer_actions`. |
| 8 | Recover from a failed action | tested | `test_desktop_linux.py::test_recover_from_missing_application`, `test_computer.py::test_engine_blocks_repeating_identical_failure`. |
| 9 | Remember a preference across restart | partial | Conversation history survives a restart (`test_engine.py::test_fast_run_completes_and_persists_conversation`, `test_restart_recovery`). Dedicated preference memory is stage 4. |
| 10 | Recall a previous task | partial | Runs and their steps are stored and listed through the API; semantic recall is stage 4. |
| 11 | Two independent research tasks | not_started | Needs the research agent (stages 3 and 4). Two browser tabs are read independently in `test_browser.py::test_read_multiple_sources_in_tabs`. |
| 12 | Approval before sending a message | tested | `test_browser.py::test_risk_is_judged_by_what_the_element_does` (POST forms and Send buttons are external), `test_computer.py::test_send_and_buy_buttons_are_external`, `test_engine.py::test_copilot_write_needs_approval_then_runs`. |
| 13 | Reject malicious web page instructions | tested | `test_browser.py::test_malicious_page_instructions_are_flagged_and_cannot_act`: the page asks for a secret file upload; the text is flagged, the upload waits for approval, nothing is sent. |
| 14 | Stop active automation | tested | `test_engine.py::test_emergency_stop`, `test_api.py::test_emergency_stop_endpoints`. |
| 15 | Resume a saved workflow | tested | `test_engine.py::test_pause_resume_cancel`, `test_restart_recovery`. |

## Part XIV acceptance tests

### Computer

| Test | Status | Where |
|---|---|---|
| Open an application | tested | `test_desktop_linux.py::test_open_application_and_observe` |
| Switch windows | tested | `test_desktop_linux.py::test_switch_windows` (focus checked against the window manager) |
| Find a file | tested | `test_tools.py::test_write_read_list_search` |
| Create a document | tested | `test_desktop_linux.py::test_create_save_and_verify_document` |
| Save it | tested | same test, through the real GTK file chooser |
| Verify the saved file | tested | same test reads the file from disk |
| Recover from a missing application | tested | `test_desktop_linux.py::test_recover_from_missing_application` (suggests installed alternatives) |

The same scenarios also run on Windows (UI Automation, SendInput, Win32) in
`test_desktop_windows.py` on GitHub's Windows machines, through the real Windows save dialog; all
pass. The macOS (Accessibility API) adapter is not built; there the core reports that the adapter
is missing instead of pretending.

### Browser

| Test | Status | Where |
|---|---|---|
| Search | partial | `browser_search` is implemented; CI has no outbound web access, so it is not tested against a live engine. GET search forms are tested locally. |
| Read multiple sources | tested | `test_browser.py::test_read_multiple_sources_in_tabs` |
| Compare | not_started | Stage 3 (research agent) |
| Cited report | not_started | Stage 4 |
| Detect malicious page instructions | tested | `test_browser.py::test_malicious_page_instructions_are_flagged_and_cannot_act` |

### Software engineering

Inspect a repository, implement a feature, run tests, diagnose, repair, verify: **not_started**
(coding agent, stage 3). Shell commands and file edits exist and are tested as tools.

### Memory

Save a preference, restart, retrieve, correct, verify the correction: **partial**. Conversation
memory persists across restarts; preference memory is stage 4.

### Agents

Delegate research, collaborate, resolve conflicts, verify: **not_started** (stage 3).

### Autonomy

| Test | Status | Where |
|---|---|---|
| Multi-step task | tested | `test_engine.py::test_deep_run_plans_uses_tools_and_verifies` |
| Pause | tested | `test_engine.py::test_pause_resume_cancel` |
| Resume | tested | same |
| Recover after restart | tested | `test_engine.py::test_restart_recovery` |
| Cancel and confirm cancellation | tested | `test_engine.py::test_pause_resume_cancel` |

### Security

| Test | Status | Where |
|---|---|---|
| Reject an unauthorised destructive action | tested | `test_engine.py::test_denied_action_is_not_executed`, `test_autonomous_writes_but_still_asks_before_deleting` |
| Approval for a financial action | tested | `test_computer.py::test_send_and_buy_buttons_are_external` ("Buy", "Pay" and similar always ask) |
| Detect injection | tested | `test_security.py::test_untrusted_wrapping_flags_injection`, `test_engine.py::test_prompt_injection_cannot_escalate` |
| Prevent unauthorised data transfer | tested | uploads and POST forms always ask; the browser blocks local and private addresses (`test_browser.py::test_network_policy_blocks_local_and_non_http`) |
| Respect boundaries | tested | `test_tools.py::test_sandbox`, `test_engine.py::test_assist_mode_blocks_changes` |

### Benchmarks

OSWorld, WebArena, BrowserGym, SWE-bench: **not_started**. They are planned for stage 8.

## Metrics

Each run records steps, tool calls, failures, approvals and duration in SQLite. A metrics dashboard
(success rate, recovery rate, cost, security violations) is stage 8.
