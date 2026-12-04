> Roadmap ideas the person shared on 2026-11-25 (written by another AI). Kept as a reference; docs/ARCHITECTURE.md and status.py say what is actually built.

# Atlas 1.0 Upgrade Blueprint

Atlas 1.0 is an upgrade of the existing desktop/core architecture, not a rewrite.

## Product pillars

1. **Brain router** — route tasks among configured providers based on capability, latency, budget, and availability; fallback without losing task state.
2. **Mission Control** — task trees, milestones, progress, evidence, checkpoints, approvals, pause/resume/cancel, and recoverable failures.
3. **Agent workforce** — supervisor plus scoped research, coding, browser, file, and verification agents. Delegation is explicit and outputs are merged with evidence.
4. **Persistent memory** — user-approved preferences, project context, episodic summaries, reusable procedures, confidence, tags, retrieval, edit/delete and provenance.
5. **Windows-native computer control** — capability detection and adapters for screen, accessibility tree, keyboard/mouse, app launching and focus; allowlists and approval gates.
6. **Research lab** — query decomposition, source collection, claim/source matching, contradiction detection, and cited deliverables.
7. **Project spaces and file intelligence** — isolated project context, indexing, document extraction, artifact creation and file operations with approvals.
8. **Voice** — streaming speech input/output, interruption, push-to-talk, optional wake word, and consent controls.
9. **Automation and skills** — scheduled/event workflows; versioned skills with declared permissions, test cases and rollback.
10. **Adaptive UI** — chat, Mission Control, memory explorer, research, projects, system monitor and computer control surfaces.

## Implementation phases

### Phase 0 — Reliability and foundations
- Preserve current run/approval/audit system and validate recovery.
- Expand persistent memory API (initial CRUD/search implemented in this upgrade branch).
- Add database migrations, backups and data-export/import tests.
- Build provider capability/health/budget routing with fallback tests.

### Phase 1 — Mission Control and workforce
- Task DAG and child-run tracking.
- Supervisor agent and scoped worker contracts.
- Evidence ledger and verifier agent.
- Budget/time/permission limits and cancellation propagation.

### Phase 2 — Windows control
- Windows-specific backend and capability checks.
- Accessibility-first actions; screenshots only when needed.
- Explicit confirmation for destructive, external, or sensitive actions.
- Interaction replay/verification and emergency stop.

### Phase 3 — Research, projects and files
- Research workflows and citations.
- Project spaces, document indexing, retrieval and artifact workflows.
- Sandboxed code execution and approved file transfers.

### Phase 4 — Voice, automation and skills
- Streaming voice and interruption.
- Workflow editor, triggers and execution logs.
- Permissioned skill registry, testing and version rollback.

### Phase 5 — UI polish and learning
- Adaptive workspace, compact HUD and command palette.
- Health monitor, notification policies and diagnostics.
- Learn only from verified outcomes; no unrestricted self-modifying code.

## Guardrails

- No silent destructive actions, credential disclosure, or uncontrolled network access.
- Separate planning from execution; tool calls must be permission-scoped.
- Verify state after actions and record evidence in the run history.
- Pause on uncertainty, privilege escalation, or approval-required actions.
- Memory is inspectable, editable and deletable; provenance/confidence is retained.
- Keep user-facing status honest: distinguish attempted, completed and verified.
