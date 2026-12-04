# The GPT architecture brief, checked against the real code

The brief asked for ten capabilities. I read the code for each one before deciding anything.
Most of the list already existed under other names. Building ten new modules on top would
have added risk and very little value. So this round fixed what was actually broken, filled
three real gaps, and added a way to *measure* Atlas, so the next round is based on numbers
instead of a wish list.

| # | Brief item | What was already there | Verdict | What this round did |
|---|---|---|---|---|
| 1 | Objective Engine | `engine.py` loop (plan, act, tools, verify, finish), with checkpoints, steer, pause, resume, cancel and e-stop | **Exists** | Fixed a real bug: a write or send that was running when Atlas stopped was **repeated** on resume. It is now written ahead (`in_flight`) and never re-run automatically. Proven by `test_resume_safety.py`, which failed before the fix. |
| 2 | Adaptive Recovery | Identical-failure block (`max_same_failure`), situation classifier, brain-wait and auto-resume | **Upgraded** | New `recovery.py` detects failure streaks, a struggling tool, no progress (the same result 3 times) and search loops. Atlas first gets told to change approach and sets the failing tool aside. If that still fails, it stops with an honest blocker report ("I stopped trying, because..."). |
| 3 | Skill Learning | Versioned routines, rollback, and a ban on secrets and approval bypass | **Built** | A clean multi-step task becomes a skill *proposal*, and only the person can accept it (API and app buttons; no model tool can). Trust comes from real outcomes: trial, then trusted after 2 good runs, needs repair after 2 failures in a row. A retired skill never runs. |
| 4 | Atlas Forge (self-building tools) | none | **Not built, on purpose** | Letting Atlas write and install its own tools breaks the "no self-modification without approval" rule and widens the attack surface. Skills cover the safe part: reusable procedures from existing tools. |
| 5 | Intelligence Pooling | Router with fallback across providers, an independent checker (`prefer_not`) | **Exists, plus Council (PR #10)** | Merged Atlas Council: different brains debate or red-team a plan, then give a 3-part verdict. No more pooling than that; on free tiers it mostly multiplies 429 errors. |
| 6 | Proactive Intelligence | Watchtower, routines at set times, tasks at a time | **Exists** | Nothing new. Retired skills are no longer scheduled. |
| 7 | Evidence-Based Memory | Meaning memory, episodes, preferences, recall of past tasks | **Exists, plus dedupe (PR #8)** | Merged the same-fact-once dedupe. |
| 8 | Universal Task Executor | The same engine loop, 10 agents, agent parts that can wait on other parts (PR #9) | **Exists** | Merged PR #9. |
| 9 | Resource Intelligence | Router rests on 429, learned per-minute token budgets, context trimming, call logs | **Mostly exists** | Nothing new. The Lab now counts model calls and tool calls per scenario, so a change that costs more shows up as "costlier". |
| 10 | Benchmark Lab | Feature self-test (needs real keys, on the laptop) | **Built** | `benchlab.py` has 32 scenarios that run the **real engine** with a scripted brain. They cover planning, safety, recovery, resume, memory, skills and limits. Every run is saved and compared with the last one (regressions, fixes, costlier, slower). `Atlas.exe --benchmark` runs it. Mutation tests show it catches a regression: undoing the resume fix or the recovery fix makes it fail. |

## What is honest to say about the numbers

- The Benchmark Lab uses a **simulated (scripted) brain**. It proves the engine's rules: approvals,
  no repeats, recovery, honesty when stuck. It does **not** prove how smart the real model is.
  The feature self-test on the laptop, with real keys, is still the evidence for that.
- About 15 tests need real Windows: UI Automation of Notepad and Calculator, and Phone Link. The cloud
  can't run them. `packaging/windows/run-tests.ps1` runs everything on the laptop with one command
  and writes `%USERPROFILE%\.atlas\test-report\TEST_REPORT.md`.
- GitHub Actions is not starting jobs (billing or spending limit), so CI checks on PRs can't run
  right now. `core/scripts/test_report.py` is the same suite, run locally, with reruns. A test
  that passes only on a rerun is reported as FLAKY, never as a clean pass.
