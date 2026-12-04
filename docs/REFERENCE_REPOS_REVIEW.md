# Review: brainstorm-mcp, brainsmith and HawkinsDB as ideas for Atlas (28 Nov 2026)

All three were unpacked into empty folders and read only. Nothing from them was run or installed, and no keys
were in them. HawkinsDB arrived twice; both zips are byte-identical.

## Verdict

| Repo | What it is | Licence | Useful for Atlas? |
|---|---|---|---|
| brainstorm-mcp 1.8.0 (Pranab Sarkar) | MCP server (TypeScript) that makes several AI models debate a question over rounds, then writes a 3-part verdict | MIT | **Yes, one idea.** Ported as Atlas Council (below). |
| brainsmith (Microsoft, parts AMD FINN) | Compiler that turns ONNX neural networks into FPGA hardware accelerators (needs Vivado) | MIT + BSD | **No.** It's chip-design tooling, unrelated to a desktop assistant. |
| HawkinsDB (harishsg993010) | "Neuroscience-inspired" memory: entities with properties and relationships in Semantic / Episodic / Procedural columns, SQLite or JSON | MIT | **Not the code. One idea for later.** |

## brainstorm-mcp

Good:
- The core idea is sound: one model gives one confident answer with no sign of where it is unsure, and when
  several disagree the disagreement is the signal.
- The verdict format is tight: Recommendation, Key tradeoffs, Strongest disagreement, with an explicit ban on
  "both have merit".
- Its red-team and Socratic prompts fit how the person works with GPT: Atlas can now attack a plan itself.
- Round answers run in parallel, and one model failing doesn't stop the debate.

Weak:
- It falls back silently. If a model fails at synthesis, another one writes it. In Atlas's router, a failed
  seat would also be quietly answered by another brain, so "three brains agreed" could really be one brain three
  times. The port pins each seat to its own brain and leaves the seat empty when that brain fails.
- It doesn't say when the models aren't independent, for example three Groq models from one company. The port
  says so in a note.
- Its cost table is for paid models, and its defaults (5-minute timeouts, 12k-character history, unlimited
  length) would blow through Groq's free 8k tokens a minute. The port asks for answers under 220 words, keeps
  6k characters of history and defaults to 2 rounds.
- Its "hosted mode" and "CLI mode" only make sense inside Claude Code or Codex. Not relevant to Atlas.

## HawkinsDB

Weak (why the code isn't used):
- Every save rewrites the whole database (`save_columns` deletes and reinserts everything), and every load
  reads it all into memory.
- Lookups are by exact lower-case name only. There is no search by meaning, which Atlas already has in
  `meaning.py` (vectors, or related words from Groq).
- It needs OpenAI keys starting with `sk-` for its LLM parts. Atlas is free-first.
- The "Thousand Brains / cortical columns" wording is branding. Underneath, it's three named lists of records.

Worth keeping for the Memory Graph step on the roadmap:
- Each property value carries a confidence and a source (`PropertyCandidate`), so a fact remembers where it
  came from and how sure Atlas is.
- Entities have typed relationships (`used_for`, `found_in`), so Atlas can answer "what's linked to Mom's birthday"
  and not just "what text mentions it".

Recommendation: add `source` and `confidence` columns plus a small relationship table to Atlas's existing
SQLite memory when the Memory Graph phase starts. Don't adopt HawkinsDB.

## brainsmith

This is FPGA accelerator tooling (ONNX to RTL, design space exploration, needs Xilinx Vivado). Nothing in it
applies to Atlas. Its YAML "blueprint" registry with inheritance is a reasonable plugin pattern, but Atlas's
skill pipeline already covers that need.

## What was built: Atlas Council (`core/atlas_core/council.py`)

- New tool `council_debate`, read-only, in a new `thinking` group. It's offered only when the request says
  debate, second opinion, red-team, poke holes, critique, devil's advocate or "what could go wrong".
- Seats are spread across providers first (Groq, OpenRouter, Gemini, local Ollama), then across models within
  a provider. Up to 4 seats, 1 to 3 rounds, in freeform, redteam or socratic style.
- `ModelRouter.complete_on` is a pinned call. It keeps the router's trimming, pacing and call log but has no
  fallback.
- It refuses honestly when fewer than two brains are ready. It flags when every seat runs on one provider, and
  when the debate stopped early.
- Tests: `core/tests/test_council.py` has 14 tests. The full suite passed: 432 passed, 26 skipped (Windows-only).

Not yet tested: a real debate on the person's laptop with their real free keys. Expect 7 to 9 model calls per
2-round, 3-brain debate, which on Groq's free allowance alone may take a minute or two.
