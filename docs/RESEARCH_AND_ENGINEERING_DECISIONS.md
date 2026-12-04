# Atlas: Research Findings and Engineering Decisions

This document records implementation decisions drawn from current product documentation and the repository audit. It separates platform facts from proposed architecture. Links were checked on 2 December 2026; provider plans, prices, features and regional availability can change.

## 1. Phone Link is a bridge, not an audio API

The current Atlas `PhoneService` uses the visible Phone Link surface to prepare calls, request user approval, hand off the dial action and inspect call state. The source's `AUDIO` declaration explicitly says Atlas cannot hear or speak on an ordinary Phone Link call.

Microsoft's public support article documents calls in the Phone Link application, but the Microsoft Q&A response says there is no exported general Phone Link API. A third-party open-source MCP server also relies on Windows UI Automation to read and act on Phone Link, and acknowledges that UI changes can break it. Therefore:

- Keep Phone Link automation isolated behind a driver with UI inspection, version checks, state confirmation and fail-closed behaviour.
- Do not promise that Atlas can listen or talk through an ordinary Phone Link call.
- Do not silently route personal call audio through a virtual audio cable.
- For live AI call co-pilot or AI answering, build a separate supported telephony route and make recording/transcription, consent, retention and cost clear.

Sources: [Microsoft Phone Link call setup](https://support.microsoft.com/en-us/windows/apps/phonelink/setting-up-calls-in-the-phone-link), [Microsoft Q&A: Phone Link API](https://learn.microsoft.com/en-us/answers/questions/1301943/phone-link-api), [unofficial Phone Link UI Automation server](https://github.com/Heartran/phonelink-mcp-server).

## 2. Two viable dedicated-line architectures

### Option A: Vapi-managed assistant with Atlas webhook tools

The current repository contains a Vapi outbound-call adapter but its automated tests use a mocked HTTP transport. The source audit found no live inbound AI answering service. Vapi's server-events documentation states that `assistant-request` must be answered within 7.5 seconds, and that this particular event is not retried. Other server events have a configurable timeout (20 seconds by default) and retry is disabled by default unless explicitly configured. This affects reliability design:

- Pre-provision a known safe assistant and return it immediately; do not perform research or long model routing in the 7.5-second selection request.
- Use `call.id` as an idempotency/correlation key so duplicate delivery does not repeat side effects.
- Set up monitoring for missed events, timeout/error outcomes and end-of-call reports.
- Make all write/external actions explicit tool calls subject to Atlas approvals and scope checks.
- Build a tested fallback when a webhook is unavailable; never rely on a retry for assistant selection.

Source: [Vapi server events](https://docs.vapi.ai/server-url/events).

### Option B: Twilio Programmable Voice + ConversationRelay or Media Streams

Twilio Media Streams can send live call audio over secure WebSockets; a bidirectional stream can also send audio back into a call. The documented setup requires a public secure WebSocket endpoint and validation of `X-Twilio-Signature`. A call can have only one bidirectional Media Stream active at a time. ConversationRelay instead handles speech-to-text and text-to-speech around a WebSocket conversation; its message protocol supports streaming text tokens and reconnect signalling.

Decision: retain Vapi as the existing adapter and evaluate Twilio as an alternative provider behind one provider-neutral `CallLine` interface. Do not add two competing telephony stacks to the client. Put credentials and webhooks in a hosted service, not in the Windows desktop app or its local-only API. Add transcript/recording toggles, explicit consent handling, retention controls, rate limits, provider signatures, per-call cost controls and a human transfer path before calling this production-ready.

Sources: [Twilio Media Streams](https://www.twilio.com/docs/voice/media-streams), [ConversationRelay WebSocket messages](https://www.twilio.com/docs/voice/conversationrelay/websocket-messages), [ConversationRelay onboarding and signature validation](https://www.twilio.com/docs/voice/conversationrelay/onboarding).

## 3. Realtime voice: separate transports and explicit turn control

OpenAI's Realtime API supports WebRTC for browser/mobile client connections and WebSockets for server-side sessions. Its docs describe event-based sessions, ephemeral client secrets and conversation-item truncation/cancellation when audio is interrupted. A desktop implementation should therefore:

- Keep long-lived provider credentials on the server side; issue short-lived session secrets for browser/WebRTC clients.
- Prefer WebRTC for browser-facing real-time audio where supported; use WebSockets for server-owned media streams.
- Treat speech start/stop, end-of-turn, interruption and cancellation as explicit state transitions.
- Stop or truncate playback on barge-in; do not continue reading a cancelled response.
- Measure first-audio latency and interruption latency on the actual microphone/speaker hardware.
- Keep a push-to-talk/manual text fallback when the microphone, permissions or audio route fails.

Sources: [Realtime API overview](https://developers.openai.com/api/docs/guides/realtime), [voice over WebRTC](https://developers.openai.com/api/docs/guides/voice-webrtc?api=realtime), [voice over WebSockets](https://developers.openai.com/api/docs/guides/voice-websockets?api=realtime).

## 4. Tauri's permission boundary needs to be deliberate

Tauri separates frontend WebView code from Rust core code. Capabilities control which windows can invoke which commands; scopes constrain some commands, but the command implementation must enforce them correctly. Its security guide also recommends a restrictive Content Security Policy and warns against loading untrusted remote scripts. For Atlas:

- Keep the main window's capabilities minimal and separate any untrusted content/viewer window.
- Do not expose generic shell execution, unrestricted filesystem access or arbitrary local URL access as broad frontend permissions.
- Validate every command argument again in Rust/Python; a UI permission is not a substitute for server-side authorisation.
- Keep the core bound to loopback, require the existing mutation header, and ensure only the packaged frontend can reach it.
- Pin CI actions and dependencies, create reproducible builds and sign release installers when release infrastructure is available.

Sources: [Tauri security model](https://v2.tauri.app/security/), [capabilities](https://v2.tauri.app/security/capabilities/), [command scopes](https://v2.tauri.app/security/scope/), [Content Security Policy](https://v2.tauri.app/security/csp/), [application lifecycle threats](https://v2.tauri.app/security/lifecycle/).

## 5. Windows UI Automation must treat element references as short-lived

Microsoft's UI Automation docs say cached element data is only valid while the UI has not changed; clients are responsible for refreshing caches, typically in response to UI events. Microsoft also warns that not all providers raise every possible event. Thus event-driven monitoring improves efficiency but does not replace final revalidation. Atlas should:

1. Capture the active window/process and the target element's identifying properties.
2. Re-discover and validate the target immediately before input.
3. Refuse if its role/name/position/parent/window no longer matches expectations.
4. Act once, then reacquire the UI tree and verify the resulting state.
5. Report `verified`, `not_verified` or `unconfirmed` with evidence; do not convert lack of error into success.

Sources: [UI Automation caching](https://learn.microsoft.com/en-us/dotnet/framework/ui-automation/caching-in-ui-automation), [UI Automation events](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-eventsforclients).

## 6. Local memory: FTS5, WAL and safe backups

SQLite FTS5 provides keyword search with relevance ranking (BM25) and supports secure-delete for its full-text index. WAL permits concurrent readers while a writer appends changes, but all database users must be on the same host; the `-wal` and `-shm` files are part of the live database state and must not be casually separated during copying. SQLite's Online Backup API can produce a consistent snapshot while the source is live.

Decision: use SQLite for the personal desktop-sized store; use FTS5 for lexical retrieval and optionally vector embeddings for semantic retrieval. Preserve provenance, use transactional updates, make delete semantics cover both canonical rows and derived indexes, and use the Online Backup API or `VACUUM INTO` for backups rather than copying only the `.db` file while open. WAL is not a network-filesystem sync strategy.

Sources: [SQLite FTS5](https://sqlite.org/fts5.html), [SQLite WAL](https://sqlite.org/wal.html), [SQLite Online Backup API](https://sqlite.org/backup.html).

## 7. FastAPI lifecycle and streaming connections

FastAPI's lifespan context is the appropriate place to initialize process-wide resources before serving requests and close them at shutdown. WebSocket routes need explicit disconnect handling and session authentication; in-memory state alone does not survive restart or span multiple workers. Atlas should keep durable task state in SQLite and use the lifespan to close provider clients, audio resources, browser sessions and watchers cleanly.

Sources: [FastAPI lifespan events](https://fastapi.tiangolo.com/advanced/events/), [FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/).

## 8. What this research does not prove

Documentation and architecture research do not establish that the user's current Windows installer, Android phone, microphone, speakers, provider account, local model, live Vapi number or network setup works. Those require a real end-to-end run with the user's target hardware and authorized service accounts. The acceptance catalog must keep those checks unverified until evidence exists.
