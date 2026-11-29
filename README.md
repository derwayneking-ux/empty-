# King Gile: After Dark (working title)

A large, fully 3D survival-horror adventure. **Nothing playable exists yet.**

- `CLAUDE.md` — standing rules for Claude Code. Read first.
- `docs/project-definition.md` — the design document (Stages A and B).
- `docs/source-audit-2.md` — what the newly received sources settle, new conflicts C11–C21, new questions D16–D20.
- `data/` — character records, moves, powers, height stages, world state, scare registry, approvals. Creator-sourced only.
- `proposals/` — ideas waiting for approval. Not read by the game.
- `sources/` — copies of the creator's source files (originals are never edited).
- `tools/checks/run_checks.py` — the 8 build checks from CLAUDE.md section 6.
- `tests/` — proves every check fails when fed a deliberate violation.

Run: `python3 -m unittest discover -s tests` then `python3 tools/checks/run_checks.py`.

Matthew's energy image (`sources/images/energy-colour-only-matthew.jpg`) is a colour and motion reference only, never his physique (rule 8).
