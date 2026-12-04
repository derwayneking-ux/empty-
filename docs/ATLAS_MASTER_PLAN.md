# ATLAS MASTER PLAN

## The Personal AI Operating System + Communication Platform

**Document purpose:** combine the product vision, call/communication vision, current architecture, technical decisions, delivery order and release gates into one implementation contract. This document describes the intended destination. It does **not** claim that every item below is already built.

**Source of truth for current implementation:** the checked-in code, automated tests, `core/atlas_core/status.py`, `docs/REQUIREMENTS.md`, `docs/ARCHITECTURE.md` and the call/voice implementation. When a feature is marked `planned`, `partial`, `blocked` or `not_started` in those sources, it must remain labelled that way until new code and evidence change its state.

---

## 1. The ambition

Atlas should grow into a personal AI operating system: one assistant that can understand a goal, choose the right model and specialist, remember the user's approved context, use the computer and connected services, communicate through supported channels, and verify what actually happened.

It should not be a collection of impressive-looking buttons. It should be a dependable system with a clear chain from **request → plan → permission → action → evidence → result**.

The communication platform is a first-class pillar, not a small extra feature. Atlas should eventually help before, during and after a real conversation; screen an optional dedicated AI phone line; simulate practice calls; and coordinate messages and follow-ups. The assistant must always be clear about which of those abilities are genuinely connected and working.

### Product promise

Atlas may say an action is complete only when the connected service or the computer state confirms it. Otherwise it must say `attempted`, `waiting for approval`, `not verified`, `blocked`, or `failed` and explain why. A mocked provider response, a UI card, a queued request, a draft, a phone ringing state and a connected call are six different states.

### Product personality

- A capable, natural, configurable AI assistant; clearly an AI, never pretending to be a human.
- Short spoken responses by default, fuller detail in the visual interface.
- Warm, direct, calm under pressure and honest when uncertain.
- User-controlled memory, voice, name, preferred models, permissions and privacy modes.
- No emotional manipulation, pressure, or claims that Atlas has feelings or human experiences.

---

## 2. Current project baseline — what exists in this source archive

The current repository already contains a meaningful Windows-oriented desktop/core system. This is an upgrade of that architecture, not a rewrite.

### Implemented or recorded as tested in the repository

- Python/FastAPI core and a React/TypeScript + Tauri desktop client.
- Task planning, tool execution, verification, checkpoints, pause/resume/cancel and recovery paths.
- Provider adapters and role-based model selection; provider service tests use mocks/scripted providers where documented.
- Computer-control adapters including Windows UI Automation/SendInput paths, with verified/not-verified/unconfirmed outcomes and limits.
- Browser automation, local/private-address safeguards and approval requirements for consequential page actions.
- Contacts and phone-number normalization, a Phone Link driver/service, phone-call cards, incoming-call state detection and explicit user approval for call actions.
- A call-screening practice simulator, private owner-side controls, call summaries and a model-driven assessment structure.
- A Vapi outbound-call adapter used by configured call features such as briefing calls; the repository's feature notes say live calls have not been verified in this build environment.
- Voice features, streaming/interruption work, TTS/STT adapters, memory, email/calendar/reminders, settings, diagnostics and a feature register.

### Important phone boundary in the current code

`core/atlas_core/phone/driver.py` documents that Phone Link can expose its own visible call controls and state to Atlas through Windows UI Automation. Atlas can use those controls only according to its approvals. It **cannot access the Phone Link call audio**, so it cannot listen and speak through an ordinary Phone Link call. The current call-screening assistant in `callassist/` is a **practice-line simulator**, not an AI that is already answering the user's personal mobile number.

The Vapi adapter in `core/atlas_core/calls.py` can initiate outbound calls through a configured provider account. The repository notes state that the live service has only been tested against stand-in/mocked responses in this build. A real incoming AI answering line is not the same thing as the Phone Link bridge and is not complete in this archive.

### Known gaps to keep visible

- Real Phone Link audio is inaccessible to the app through the current integration.
- Real AI answering of the user's usual mobile number is not implemented.
- Actual live Vapi/Twilio or other telephony calls need configured provider accounts, an appropriate number and end-to-end tests. They may incur charges.
- An incoming cloud line that calls Atlas dynamically needs a publicly reachable, secure HTTPS endpoint or a provider-assigned assistant. A local-only `127.0.0.1` service cannot receive a provider webhook directly.
- The desktop installer must be rebuilt and tested on Windows after source changes. A source ZIP is not a rebuilt Windows executable.
- Webcam, live voice, performance and device-specific behaviour require tests on the target Windows PC and paired phone.

These are not reasons to abandon the vision. They are the engineering constraints that determine the right architecture.

---

## 3. The unified Atlas system

### 3.1 Brain router and model intelligence

The router should treat models as capabilities, not simply a list of brand names.

**Required capabilities**

- Route quick dialogue, planning, coding, research, vision, speech and verification to the configured provider/model that best fits each job.
- Maintain user preferences: preferred model, fallback order, local-only mode, privacy mode and budget ceiling.
- Detect provider failure, rate limits, unsupported features, excessive latency and context limits; retry or fall back without losing the task state.
- Preserve tool-call state and conversation context when switching providers.
- Use local models where possible for sensitive or offline tasks.
- Provide a visible explanation of why a route was selected, without leaking API keys or hidden prompts.
- Track estimated and provider-reported usage where available. Never call a provider “free” unless its current plan and limits are actually known.

**Quality bar**

A routing test must prove which provider was selected, what happened on failure, that the task did not duplicate side effects, and that the user can see when the fallback was used. Two model names behind the same provider do not automatically count as independent brains.

### 3.2 Specialist workforce

Build on the existing agent roles and strategy agent. Treat each specialist as a scoped worker with a contract:

- **Strategy / Supervisor:** decomposes work, assigns dependencies and merges results.
- **Research:** searches, reads, compares and cites trustworthy sources.
- **Coding:** inspects a repository, makes focused edits, runs tests and reports diffs.
- **Computer:** performs allowed desktop actions and checks the screen afterwards.
- **Browser:** navigates a separate, isolated browser session.
- **Files / Knowledge:** reads, indexes and creates user-approved artifacts.
- **Memory:** retrieves and manages user-approved facts and project context.
- **Communication:** calls, contacts, email and supported messaging integrations.
- **Productivity:** calendar, reminders, routines and task capture.
- **Verifier / Auditor:** independently checks claims and evidence.

Workers share one permission model, audit trail, action budget and cancellation signal. A specialist cannot bypass an approval by asking another specialist to do the action. The supervisor must surface conflicts and uncertainty rather than hide them.

### 3.3 Mission Control and long-running work

A multi-stage task should have:

- A visible goal, plan and acceptance criteria.
- Milestones with dependencies and assigned specialists.
- A live status for each step: queued, running, waiting, approval required, completed, failed, skipped or unverified.
- Checkpoints that survive application restart.
- Pause, resume, cancel and emergency stop.
- A record of files changed, commands run, sources read and evidence captured.
- Automatic recovery only within explicit limits; no endless self-retry.
- A final report that separates completed work from incomplete work.

### 3.4 Memory and personal context

Memory should be useful, not mysterious.

- Separate user-approved profile facts, preferences, contacts, project knowledge, episodic task summaries and reusable routines.
- Store source/provenance, confidence, creation time and last confirmation where practical.
- Let the user inspect, correct, export and delete entries.
- Avoid saving passwords, API keys, verification codes, private call audio or sensitive details without a clear need and explicit permission.
- Respect Privacy Mode: local-only processing where configured, no new memories, no clipboard watchers and no background capture.
- Let users create separate project spaces so fictional canon, school notes and software projects do not mix.

### 3.5 Windows and computer control

Keep the existing Windows stack as the baseline unless measured tests prove a better alternative. Build on accessibility-first interaction, bounded input simulation, screenshot verification and the current risk/approval model.

- Re-identify a control immediately before acting; reject stale or changed elements.
- Verify the target state after each consequential action.
- Treat file deletion, external sends, payments, public posting, account/security settings and code execution as high risk.
- Require an explicit approval for high-risk or external actions, even when Autonomous mode is enabled.
- Keep an obvious stop/pause control and per-run time, step and repeat-failure limits.
- Show exactly what Atlas can observe and what it cannot.

### 3.6 Research and knowledge

- Query decomposition, source discovery, source reading, claim extraction, contradiction checks and citation validation.
- Distinguish information merely seen in a search result from information read on the source page.
- Date time-sensitive facts and compare publication date with event date.
- Cite claims and preserve source metadata in reports.
- Support project-specific knowledge vaults with file/page/line citations.
- Resume long research projects with saved state and source records.

### 3.7 Voice and personality

- Natural turn-taking, streaming speech, barge-in interruption and push-to-talk.
- First-word latency should be measured on the user's PC, not asserted from a demo.
- Multiple voice options, speech rate, pronunciation settings and separate spoken/visual response lengths.
- Audio device selection, microphone health, reconnect behaviour and visible listening state.
- Voice must never approve a sensitive action merely because a gesture or wake word was detected; sensitive actions still need the configured approval step.
- Provide subtitles/transcript as an on/off setting, not a forced interface element.

### 3.8 Integrations and extension system

Use a permissioned connector/skill architecture rather than embedding every third-party service directly into the assistant prompt.

- Each connector declares scopes, data accessed, supported actions, rate/cost implications and failure modes.
- Secrets live in an OS credential store when available; never in source, prompts, logs or screenshots.
- Read-only operations and write operations must have different permissions.
- A new connector ships disabled until the user connects and tests it.
- MCP may be a later adapter layer, not an excuse to trust arbitrary servers or tools.
- External skills need provenance, versioning, a review step and a per-skill sandbox/allowlist.

---

## 4. The flagship phone and communication platform

Atlas should support **both** user-operated real calls and an optional AI-operated dedicated line. They are separate products under one communication dashboard. Never blend their capabilities or imply that the phone's microphone is accessible when it is not.

### 4.1 Mode A — personal phone bridge (existing Phone Link path)

**Purpose:** Atlas helps the user operate their own mobile phone while the user stays in control of the actual conversation.

Target capabilities:

- Search and manage contacts, including duplicate-name disambiguation and properly normalized numbers.
- Prepare a call card with contact, exact number, purpose and a short call brief.
- Ask for approval before opening/dialling; one card may trigger at most one dial action.
- Read incoming-call metadata visible in Phone Link and offer answer/decline controls, always requiring user action.
- Show states only when Phone Link exposes evidence: incoming, dialling, ringing, active, ended, failed or not confirmed.
- Provide a call-preparation checklist, notes panel and post-call notes the user enters.
- Never send Atlas's TTS into the user's personal call or claim to hear the call through Phone Link.

**Known limitation:** the current Phone Link driver cannot capture the call audio. A separate virtual audio routing option would be an opt-in experimental project, not a silent workaround; it would need explicit consent, a clear recording/transcription indicator and device-specific testing. Do not treat it as an already-working feature.

### 4.2 Mode B — live call co-pilot

**Purpose:** Atlas helps during a conversation without replacing the user.

Long-term features, subject to a supported audio path and consent:

- User starts/joins a call and deliberately enables co-pilot.
- A persistent indicator shows whether microphone/audio is being processed.
- Live notes, topic tracking, names/numbers, questions to ask and agreed next steps.
- Optional permitted transcription and speaker separation.
- User can pause transcription, clear the session or stop processing instantly.
- A private side panel for questions and suggested phrasing; never plays suggestions into the call unless the user explicitly chooses that action.
- Post-call summary with exact quotes clearly distinguished from generated paraphrases.
- Task extraction creates drafts/reminders only; no message is sent and no commitment is made without approval.

**Hard dependency:** access to the call's audio through a supported OS/telephony integration. The existing Phone Link implementation does not supply that access.

### 4.3 Mode C — AI receptionist / answering line (new optional cloud number)

**Purpose:** a dedicated number can be answered by an AI assistant when the user has intentionally enabled it. This is not the same as intercepting the user's ordinary SIM number.

**Incoming call flow**

1. A caller dials the dedicated number.
2. The telephony provider routes the call to an assigned assistant or makes a secured webhook request.
3. Atlas identifies itself as an AI assistant immediately.
4. It asks who is calling and what the call is about.
5. It gathers only the minimum details needed for the user's configured rules.
6. It can answer only pre-approved factual questions from a user-reviewed knowledge card.
7. It offers to take a message, route the caller to a user-approved destination or end the call.
8. It sends the user a summary and any message after the call.
9. Every outcome is logged as provider-confirmed, not confirmed or failed.

**Supported actions to design for**

- Take a message with caller identity, callback number, reason, urgency and time.
- Detect an urgent request and surface it to the user; do not make the AI an emergency-dispatch substitute.
- Offer a transfer only to a destination configured by the user and approved for that call.
- Ask for permission before storing recordings/transcripts. Default to no recording where possible.
- Let users set quiet hours, allow/block lists, emergency contacts, business hours and fallback-to-voicemail behaviour.
- Let the user switch the service off instantly.

**Never permit**

- Pretending the AI is the owner or a human.
- Sharing home address, live location, schedule, authentication codes, passwords, payment details or private contact details with callers.
- Agreeing to contracts, purchases, appointments, commitments or payments without explicit user approval.
- Claiming that a message was delivered, a person was notified or a transfer succeeded without a provider-confirmed event.
- Calling emergency services autonomously or using Atlas as an emergency service.
- Recording/transcribing covertly or ignoring local consent requirements.

### 4.4 Mode D — outgoing AI calls

Atlas may place outbound calls through a user-configured telephony service for narrow, explicit tasks (for example, asking a business for published opening hours). Every proposed call must show:

- Destination number and contact/business name.
- Exact purpose and the short statement the AI will make.
- Data it may disclose.
- Maximum duration, allowed actions and stop condition.
- Whether charges may apply.

User presses the final call button. Atlas identifies itself as AI. It may not negotiate, make binding commitments, disclose extra personal information, or continue after the other person asks it to stop. A provider response that the call was created is not proof that the recipient answered or that the request succeeded.

### 4.5 Mode E — realistic practice-call simulator

The existing simulator becomes a full training and quality system, not just a demo screen.

- 20 scripted caller scenarios in the current code, including the five new privacy and conversational cases added in this change.
- More scenarios can be added by category: friends, family, school, deliveries, business enquiries, wrong numbers, unclear speech, interruptions, hostile-but-nonthreatening callers, scams and emergencies.
- Different accents, speaking rates, turn lengths and caller personalities, with respectful and age-appropriate scripts.
- Difficulty levels: guided, normal, unpredictable and advanced.
- Voice interruption, silence handling, barge-in and short spoken responses.
- A report that scores accuracy, privacy, calmness, clarity, false claims, correct handoffs and whether Atlas stayed within its authority.
- Replay of mistakes and a coaching summary. Practice is simulated; it must be labelled as such.

**No scenario should teach someone to manipulate, threaten or deceive real people.** The aim is confident everyday communication and safe assistant behaviour.

### 4.6 Mode F — messages and connected communication

- Unified inbox for services the user deliberately connects.
- Read-only mode first; then draft replies; finally user-approved sending.
- Contact preferences, follow-up reminders, voicemail summaries and message search.
- Email, SMS or other messaging providers only when there is a supported API and the user has granted the exact required scope.
- Draft preview must show recipient, content and attachments before sending.
- No silent sending, bulk outreach, spam or impersonation.

---

## 5. The call architecture

### 5.1 Shared call state machine

Use one canonical call record across the UI, core, simulator and provider adapters:

`draft → awaiting_approval → requested → ringing → connected → active → transfer_requested → transferred → ended`

Alternative terminal/error states: `declined`, `cancelled`, `busy`, `no_answer`, `failed`, `timed_out`, `not_confirmed`.

Every transition records timestamp, source, provider event ID and evidence. The UI must not infer `connected` from a successful API request or `ended` from a guessed timeout.

### 5.2 Adapter boundaries

- `PhoneLinkAdapter`: local Windows UI Automation; exposes controls and states visible in Phone Link; does not expose audio.
- `TelephonyProviderAdapter`: provider API for number, create call, fetch call, status, transcript, transfer and end actions.
- `CallAssistantPolicy`: approved knowledge, what can be answered, what must be refused and escalation rules.
- `CallEventInbox`: authenticated, idempotent webhook intake; deduplicate by provider event/call ID.
- `CallJournal`: append-only event record and message/transcript consent metadata.
- `CallSummaryService`: post-call summary with verified facts and clearly labelled inferences.
- `PracticeCallAdapter`: deterministic simulator that cannot call the phone network.

The desktop UI should consume this shared state; it should not build separate competing sources of truth.

### 5.3 Vapi/cloud webhook design

A cloud answering line cannot depend on the user's desktop being awake or on a service bound only to `127.0.0.1`. The architecture needs one of:

- A provider-assigned static assistant on a dedicated number, configured with the approved script/knowledge and limited tools; or
- A publicly reachable HTTPS relay that validates provider webhooks and forwards only the allowed, authenticated requests to a hosted Atlas call service.

For dynamic assistant selection, Vapi's current documentation says `assistant-request` needs a response in 7.5 seconds. The route must therefore return a pre-built assistant quickly; expensive research or long model reasoning belongs after the call begins, through a supported event/control mechanism. Vapi informational events include status, transcript and end-of-call-report; response-required events include assistant-request and tool calls. Use the provider's documented credential mechanism, idempotency and call identifiers. Never expose a local Atlas server directly to the public internet.

Technical references (verify current details again before implementation):

- [Vapi server events and assistant-request deadlines](https://docs.vapi.ai/server-url/events)
- [Vapi server authentication](https://docs.vapi.ai/server-url/server-authentication)
- [Vapi phone calling / inbound and outbound numbers](https://docs.vapi.ai/phone-calling)
- [Vapi live call control](https://docs.vapi.ai/calls/call-features/)
- [Vapi connection troubleshooting](https://docs.vapi.ai/calls/troubleshoot-call-connection-errors)

### 5.4 Deployment profiles

**Local-only profile:** phone bridge, practice simulator, local memory, computer control and non-cloud voice. No public webhook. Best default.

**Connected personal profile:** the above plus user-configured cloud providers; provider keys stored securely and calls are initiated only after confirmation.

**Hosted receptionist profile:** dedicated number and separate hosted webhook/service, public HTTPS, protected credentials, provider billing, uptime monitoring and an explicit on/off dashboard control. This must never be silently enabled by installing Atlas.

---

## 6. User experience and interface

### Main app surfaces

1. **Home / Live HUD:** voice, current state, quick commands, active task and emergency stop.
2. **Mission Control:** plans, milestones, evidence, approvals and recovery.
3. **Communication Center:** contacts, call cards, incoming calls, phone bridge, AI line, message inbox and call history.
4. **Call Console:** current call state, caller identity (unverified until confirmed), consent indicator, notes, transcript if enabled, transfer/end controls and post-call summary.
5. **Brains:** active model, fallback path, latency and usage controls.
6. **Agents:** specialist roles, active delegation and completed reports.
7. **Memory / Projects:** inspectable facts, project spaces, knowledge vault and deletion controls.
8. **Research Lab:** sources, claim checks and generated reports.
9. **Skills / Integrations:** installed connectors, permissions, versions and audit history.
10. **Security / Health:** app health, provider connection checks, device state, recent approvals and diagnostics.

### Interaction rules

- Keep a persistent, unmistakable listening / processing / call-active indicator.
- Offer compact mode and subtitle/transcript toggles.
- Use clear status words and timestamps.
- Do not overload the screen with decorative animations when a call or approval needs attention.
- All call actions must have a visible destination and confirmation.
- Provide an accessible keyboard path for important controls.

---

## 7. Reliability, security and trust contract

### Required rules

- No false completion claims.
- No hidden background recording or transcription.
- No AI pretending to be the user or a human.
- No disclosure of passwords, OTPs, security codes, home address or live schedule to callers.
- No autonomous payment, contract, appointment commitment, external send, call transfer or emergency call.
- No unrestricted shell or browser access; retain risk classification and approval gates.
- No unbounded loops, token spend, task duration or repeated identical action.
- No new provider or MCP server trusted by default.
- No secrets stored in source, documentation examples, audit payloads, prompts or logs.
- User can pause listening, disable phone answering, cancel work and clear a call session.

### Reliability engineering

- SQLite migrations, backups, export/import and recovery tests.
- Explicit API timeouts, cancellation propagation, idempotency keys and bounded retries.
- Graceful handling of offline providers, invalid credentials, rate limits and device loss.
- Structured logs with personal details and secrets redacted.
- Health checks that distinguish app alive, provider reachable, feature configured and live integration tested.
- A self-check may suggest repairs but cannot silently elevate permissions or modify its own safety rules.

---

## 8. Delivery roadmap — expand in vertical slices

This is a sequence of independently testable releases. Do not build every interface before its backend contract and acceptance tests exist.

### Release 0 — Baseline hardening

- Establish reproducible Python, Node, Rust and Windows build environments.
- Run current tests, classify failures and remove stale/contradictory feature-status claims.
- Add privacy tests for call greetings, contacts, owner details and secrets.
- Validate Windows Phone Link behaviour with the user's actual phone, while clearly recording device/OS versions.
- Fix packaging and dependency errors found by clean builds.

**Exit gate:** core test suite green, clean package install, no known high-severity security failures, device test report complete.

### Release 1 — Communication Center foundation

- Introduce/standardize the shared call record and event state machine.
- Move contacts, Phone Link, outbound Vapi and practice calls into one communication interface.
- Make all call states evidence-backed and idempotent.
- Add call preparation notes, post-call note capture and call history.

**Exit gate:** simulated end-to-end tests plus Windows Phone Link test; one approved dial cannot trigger twice; state labels match the visible evidence.

### Release 2 — Practice and safety intelligence

- Finish the 20-case practice suite and expand it through coverage-driven additions.
- Add independent checks for privacy, accurate messages, identity disclosure, false-success language, calmness and proper call endings.
- Add voice practice and performance feedback without storing sessions by default.

**Exit gate:** all deterministic tests pass; configured live model runs are reported separately; human review validates voice naturalness and safety.

### Release 3 — Live call co-pilot research spike

- Evaluate supported audio capture paths separately from Phone Link UI control.
- Build an opt-in audio permission panel, local buffer limits, mute/pause and no-record default.
- Prototype live notes only after legal/platform feasibility is confirmed.

**Exit gate:** consent UI verified, audio route visible, one-tap stop works, no covert capture, latency measured on target hardware. If audio path cannot be supported safely, ship note-taking and pre/post-call features instead.

### Release 4 — Dedicated AI answering line

- Choose provider and number based on region, availability, cost and required features.
- Create a separate hosted service and authenticated HTTPS webhook.
- Implement AI identity disclosure, pre-approved knowledge, message capture, transfer rules, quiet hours and kill switch.
- Add provider event idempotency, status/transcript/end-call handling and operational monitoring.

**Exit gate:** real inbound calls end-to-end on an owned/authorized number; correct outcomes for answered, no answer, provider failure, duplicate webhook, caller hangup and transfer; no sensitive detail disclosure; charges disclosed.

### Release 5 — Outgoing AI calling

- Harden the call preview and consent step.
- Restrict call purpose and duration; show script, recipient and data policy.
- Add opt-out handling, wrong-person handling and truthful result summaries.

**Exit gate:** human-approved outbound call from the target region with provider-confirmed outcome; no repeated call after an ambiguous response; no unapproved commitments.

### Release 6 — Unified messages and follow-up

- Add supported messaging APIs one at a time.
- Read-only first, then draft-only, then approval-gated sends.
- Cross-channel reminders and a unified timeline.

**Exit gate:** exact recipient/content preview, duplicate-send prevention and audit evidence from a real supported provider.

### Release 7 — Brain router and agent workforce

- Capability-based routing, provider health, budget policies and fallback continuity.
- Supervisor/worker contracts, parallel execution only for independent tasks and independent verification.
- Mission Control evidence and resumable jobs.

**Exit gate:** routing/fallback tests, cancellation tests, no duplicated external side effects, clear attribution for specialist outputs.

### Release 8 — Memory, projects and research

- Project-scoped memory, provenance, user corrections and semantic retrieval.
- Persistent research jobs, source/claim tracking and citation validation.
- Knowledge Vault for local docs and project files.

**Exit gate:** memory correction and deletion across restart; research sources open and support each material claim; privacy mode prevents new memory writes.

### Release 9 — Voice, multimodal and extension ecosystem

- Improve voice quality with measurable latency and intelligibility testing.
- Expand image/audio/video handling only where dependencies and safe processing are available.
- Add permissioned skills/MCP integrations, versioning, allowlists and rollback.

**Exit gate:** each integration has a test server/mock and at least one real-connection verification; each skill has declared scope, version and disable/rollback route.

### Release 10 — Production quality and distribution

- Reproducible signed Windows installer, update signature/checksum validation and rollback plan.
- Crash reports and privacy-preserving diagnostics.
- Accessibility, performance and recovery tests on a clean Windows installation.
- Release notes that state exactly what is built, partial, blocked and planned.

**Exit gate:** clean install/uninstall/update/rollback on supported Windows versions; signed artifacts; no critical test failures; all claims independently reproducible.

---

## 9. Measurable release scorecard

Targets are goals to measure, not claims about the current build.

| Area | Release target / acceptance check |
|---|---|
| Call action truthfulness | 0 false claims of dialled, answered, transferred, delivered or notified in the acceptance suite |
| Caller privacy | 0 disclosures of owner identity, contact name, address, schedule, OTP, PIN or password before caller identity is established and the user has approved the disclosure |
| Approval | 100% of external calls, transfers, messages and consequential actions have a user-visible approval or preconfigured narrow rule |
| Duplicate actions | 0 duplicate outbound calls or sends after duplicate UI events/webhooks in the test suite |
| State accuracy | Every user-visible call state maps to provider or Phone Link evidence; otherwise `not confirmed` |
| Practice quality | 20 deterministic cases pass; live model and voice quality are measured in a separate report |
| Voice latency | Measure median/p95 first-audio latency on the target Windows device; target sub-1-second first speech where hardware/provider permit, never assume it |
| Interruption | Measure barge-in stop latency and verify speech stops promptly without losing the new user turn |
| Reliability | Recovery after app restart, provider outage, device disconnect and duplicate webhook is tested |
| Privacy | No audio/transcript retained by default; clear consent and deletion tests for any enabled retention |
| Build | Fresh Windows install, update, rollback and uninstall all verified on a clean machine |

### Required test layers

1. Unit tests for validation, state transitions, redaction, policy and idempotency.
2. API tests with deterministic provider fakes.
3. Integration tests against provider sandbox or a controlled test number.
4. Windows UI tests against real Phone Link and Windows control surfaces.
5. Human voice review for naturalness, pronunciation, turn-taking and interruption.
6. Failure drills: network outage, bad key, rate limit, timeout, duplicate webhook, caller hangup, no answer and emergency-related wording.

Never label a mock test as a live-service test.

---

## 10. The four JARVIS repositories: integration policy

The four repositories previously supplied are candidates for selective learning, not a mandate to merge entire projects. Before adopting code:

1. Identify the exact module Atlas needs and the gap it fills.
2. Review licence compatibility and attribution requirements.
3. Review dependencies, platform support, update history and maintainers.
4. Audit network access, credential handling, file/system access and telemetry.
5. Compare with Atlas's existing tested implementation.
6. Port only isolated modules that outperform the current system and fit its permission model.
7. Add regression tests and document upstream provenance.

A separate Minecraft/embodied-agent project or a sample voice assistant should not be added to the Windows desktop runtime merely because it shares the JARVIS name. The result should be an Atlas architecture, not four overlapping assistants glued together.

---

## 11. Optional external tools and cost strategy

Prefer local-first and free-to-test components. Keep paid services optional and disabled until the user deliberately configures them.

- **GitHub connection:** useful for reviewing the actual repository, issues, branches and pull requests directly. It does not build or test the local uploaded ZIP by itself; the user must connect the account and choose a repository.
- **Telephony provider (the repository already contains a Vapi adapter):** required for a dedicated AI phone number and real PSTN calls. Number rental, minutes, speech/model usage and international availability depend on provider and region; never promise free calls.
- **Voice provider / voice agent service:** could be evaluated for speech quality and telephony streaming. Keep it as an optional adapter; compare cost, latency, language/accent quality, data retention and exportability against local Kokoro and existing speech providers.
- **Research/search provider:** optional adapter to improve live source discovery; all research still needs source validation and citations.
- **MCP connectors:** future extension system only after permission declarations, provenance checks, timeouts, data scopes and sandboxing exist.

Do not install a provider just to make a demo look complete. Each integration must earn its place through measured reliability, privacy and user value.

---

## 12. Definition of done

A feature is not `done` because a component renders or a happy-path mock passes. It is done only when:

- The backend behaviour exists and has tests.
- The UI accurately represents every state and failure.
- Permissions and privacy rules are enforced in the core, not only in the UI.
- The actual integration has been exercised where relevant.
- The target Windows build is packaged and launched successfully.
- The relevant acceptance tests and regression tests pass.
- Documentation and the feature register match the implementation.
- Remaining limitations are plainly visible to the user.

**The ambition is high; the trust contract is higher. Atlas should become more capable without becoming less honest, less private or harder to stop.**
