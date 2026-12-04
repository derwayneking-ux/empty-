"""Adaptive recovery: notice when a task's approach is failing, and change it instead of repeating it.

The Situation Engine (situation.py) explains one failed step. The engine already refuses to repeat an *identical*
failed call. Neither catches the slower ways a task gets stuck, which are the ones seen on the laptop and in tests:

- one tool keeps failing with slightly different arguments (a selector, a query, a path) - "tool_struggling";
- the same call keeps returning the same thing, so nothing new is learned - "no_progress";
- search after search with nearly the same words and no new pages read - "search_loop";
- several steps in a row fail, whatever the tool - "failure_streak", and if it goes on, "give_up".

This module only reads a task's own record of tool calls (state["trail"]); it never calls a model, never runs a
tool and never changes an approval. The engine turns what it finds into a short note for the model (once per kind),
blocks a tool that keeps failing for the rest of the task, and on "give_up" ends the task honestly with what failed
and what was found, rather than spending the step limit on more of the same. Every intervention is recorded as a
"recovery" step, so the Black Box and the Benchmark Lab can count how often Atlas got stuck and whether it got out.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

# Thresholds. Small on purpose: free brains have few calls a minute to waste.
STRUGGLE_AFTER = 3     # failures of one tool (any arguments) before it is set aside for this task
SAME_RESULT_AFTER = 3  # identical successful results in a row before "no progress"
SEARCH_LOOP_AFTER = 4  # near-identical searches before "search loop"
STREAK_AFTER = 4       # failed steps in a row before the model is told to change approach
GIVE_UP_AFTER = 6      # failed steps in a row before the task stops and reports the blocker
TRAIL_KEEP = 60

SEARCH_TOOLS = re.compile(r"(search|web_research|browser_open|read_link|find)", re.I)
_WORD = re.compile(r"[a-z0-9]+")


def _sig(text: str) -> str:
    """A fingerprint of a result, ignoring times and numbers that change on every call."""
    norm = re.sub(r"\d+", "#", (text or "")[:1500].lower())
    return hashlib.sha1(norm.encode("utf-8", "ignore")).hexdigest()[:12]


def _query(args: dict[str, Any]) -> str:
    for k in ("query", "q", "question", "url", "text", "name", "pattern"):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            return v
    return ""


def _similar(a: str, b: str) -> bool:
    wa, wb = set(_WORD.findall(a.lower())), set(_WORD.findall(b.lower()))
    if not wa or not wb:
        return a.strip().lower() == b.strip().lower()
    return len(wa & wb) / len(wa | wb) >= 0.6


def record(state: dict[str, Any], tool: str, args: dict[str, Any], ok: bool, output: str, new_sources: int = 0) -> None:
    """Add one finished tool call to the task's trail (kept in the checkpointed state, so it survives a restart)."""
    trail = state.setdefault("trail", [])
    trail.append({"tool": tool, "q": _query(args)[:200], "ok": bool(ok), "sig": _sig(output), "new": int(new_sources)})
    del trail[:-TRAIL_KEEP]


@dataclass
class Intervention:
    kind: str
    reason: str
    tool: str = ""
    advice: list[str] = field(default_factory=list)

    def note(self) -> str:
        steps = " ".join(f"{i}) {a}" for i, a in enumerate(self.advice, 1))
        return f"[Atlas recovery: {self.kind.replace('_', ' ')}] {self.reason}. Change approach now. {steps}".strip()

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "reason": self.reason, "tool": self.tool, "advice": self.advice}


def _streak(trail: list[dict[str, Any]]) -> int:
    n = 0
    for t in reversed(trail):
        if t["ok"]:
            break
        n += 1
    return n


def assess(state: dict[str, Any]) -> Intervention | None:
    """The most serious new problem in the trail, or None. Kinds already raised in this task are not raised again,
    except give_up, which ends the task."""
    trail: list[dict[str, Any]] = state.get("trail") or []
    if not trail:
        return None
    raised = set(state.get("recovery_raised") or [])
    streak = _streak(trail)
    failed_tools = sorted({t["tool"] for t in trail[-streak:]}) if streak else []

    if streak >= GIVE_UP_AFTER and "failure_streak" in raised:
        return Intervention("give_up", f"{streak} steps in a row failed ({', '.join(failed_tools)}) even after changing approach",
                            advice=["stop and report the blocker"])
    if streak >= STREAK_AFTER and "failure_streak" not in raised:
        return Intervention("failure_streak", f"the last {streak} steps all failed ({', '.join(failed_tools)})",
                            advice=["stop repeating these tools",
                                    "use a read-only tool to check the current state, or a different tool for the same goal",
                                    "if nothing else can work, answer with what you have and say exactly what is blocking you"])

    counts: dict[str, int] = {}
    for t in trail:
        if not t["ok"]:
            counts[t["tool"]] = counts.get(t["tool"], 0) + 1
    for tool, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        key = f"tool_struggling:{tool}"
        if n >= STRUGGLE_AFTER and key not in raised and tool not in (state.get("avoid") or []):
            return Intervention("tool_struggling", f"{tool} has failed {n} times in this task with different inputs", tool,
                                [f"don't use {tool} again in this task (Atlas will refuse it)",
                                 "use another tool or route to the same goal",
                                 "or tell the user what didn't work"])

    tail = trail[-SAME_RESULT_AFTER:]
    if (len(tail) == SAME_RESULT_AFTER and all(t["ok"] for t in tail) and len({(t["tool"], t["sig"]) for t in tail}) == 1
            and "no_progress" not in raised):
        return Intervention("no_progress", f"{tail[0]['tool']} returned the same result {SAME_RESULT_AFTER} times in a row",
                            tail[0]["tool"], ["you already have this result: use it",
                                              "answer now, or try something that could give new information"])

    searches = [t for t in trail if SEARCH_TOOLS.search(t["tool"]) and t["q"]]
    if len(searches) >= SEARCH_LOOP_AFTER and "search_loop" not in raised:
        last = searches[-SEARCH_LOOP_AFTER:]
        if all(_similar(last[0]["q"], t["q"]) for t in last[1:]) and sum(t["new"] for t in last[1:]) == 0:
            return Intervention("search_loop", f"{SEARCH_LOOP_AFTER} searches with nearly the same words found nothing new",
                                last[-1]["tool"], ["search for a different aspect, a specific site, or other words",
                                                   "or write the answer from what you already found, saying what is missing"])
    return None


def mark(state: dict[str, Any], iv: Intervention) -> None:
    """Remember the intervention so it isn't repeated, and set a struggling tool aside for the rest of the task."""
    raised = state.setdefault("recovery_raised", [])
    raised.append(f"{iv.kind}:{iv.tool}" if iv.kind == "tool_struggling" else iv.kind)
    if iv.kind == "tool_struggling" and iv.tool:
        avoid = state.setdefault("avoid", [])
        if iv.tool not in avoid:
            avoid.append(iv.tool)


def blocker_report(state: dict[str, Any], found: str) -> str:
    """The honest ending for give_up: what failed, and anything useful found before it did."""
    trail = state.get("trail") or []
    failed = [t for t in trail if not t["ok"]][-6:]
    lines = [f"- {t['tool']}" + (f" ({t['q'][:80]})" if t["q"] else "") for t in failed]
    out = ("I stopped trying, because the same approach kept failing and more attempts would only repeat it. "
           "Nothing further was changed.\n\nWhat failed:\n" + "\n".join(lines))
    if found:
        out += f"\n\nWhat I had found before that:\n{found}"
    return out + "\n\nTell me what to try differently, or check the failing step yourself."


def summary(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """For the Benchmark Lab and Black Box: how often recovery stepped in, and whether the task finished anyway."""
    ivs = [s for s in steps if s.get("kind") == "recovery"]
    kinds: dict[str, int] = {}
    for s in ivs:
        k = (s.get("payload") or {}).get("kind", "?")
        kinds[k] = kinds.get(k, 0) + 1
    return {"interventions": len(ivs), "kinds": kinds}
