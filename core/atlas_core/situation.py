"""Situation Engine: when a step fails, say why from the facts and list the safe next steps.

Before this, a failed step reached the model as a bare error and the model guessed. Now every failure is
classified by rules (not by the model's opinion) into one of a few kinds, and the model gets a short note: what
went wrong, and the alternatives Atlas allows for that kind of failure, naming only tools it actually has.

It doesn't plan, act or approve anything. The approval policy still checks every call, and the existing limit
on repeating an identical failed action still stops loops. The classification is also recorded as a step, so the
Black Box (`black_box`) can show each failure, what was tried next, and whether it recovered.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# (kind, pattern, plain reason). First match wins, so specific rules come before general ones.
RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("needs_approval", re.compile(r"\b(declined|not approved|needs? (your )?approval|rejected by the user)\b", re.I),
     "the step needs your approval, or you declined it"),
    ("blocked_by_policy", re.compile(r"access denied|outside the readable|limited to the workspace|won't read it|is switched off|refusing to|not allowed|blocked by policy", re.I),
     "Atlas's safety rules don't allow this"),
    ("ui_changed", re.compile(r"ui changed|element \S+ (changed|moved|is now|no longer exists)|has moved since|wasn't in the last observation|bad element reference|observe again", re.I),
     "the screen changed since Atlas last looked"),
    ("window_gone", re.compile(r"no visible window|window \S+ no longer exists|not visible|could not give focus|couldn't focus", re.I),
     "the window isn't there or couldn't be brought to the front"),
    ("element_missing", re.compile(r"no accessible actions|has no on-screen position|not an editable text field|refused the '|text field refused|not found on the page|no element|selector|timeout .* waiting for", re.I),
     "the button or field couldn't be used the way Atlas tried"),
    ("app_missing", re.compile(r"no installed application matches|is not installed|not on path|command not found", re.I),
     "the app or command isn't installed"),
    ("input_blocked", re.compile(r"windows blocked the input|running as administrator|screen is locked|refused to move", re.I),
     "Windows blocked the input (an administrator app or a locked screen)"),
    ("brain_busy", re.compile(r"\b(429|rate.?limit|too many requests|overloaded|busy)\b", re.I),
     "the service is busy right now"),
    ("no_network", re.compile(r"couldn't reach|could not reach|didn't answer|connecterror|connecttimeout|timed out|network|name resolution|unavailable", re.I),
     "the network or the service didn't answer"),
    ("not_found", re.compile(r"does not exist|doesn't exist|no .{0,30}matches|found nothing|couldn't find|no such|there's no", re.I),
     "what was asked for wasn't found"),
    ("bad_input", re.compile(r"\b(give|must be|needs? (a|some|at least)|unknown|is not an?|pick a number|use iso|could not read the time)\b", re.I),
     "the request was missing something or was in the wrong form"),
]

# For each kind: (tool that must exist, or "" for advice that needs no tool, the step in plain words).
ALTERNATIVES: dict[str, list[tuple[str, str]]] = {
    "ui_changed": [("computer_observe", "observe the window again and use the new element references"),
                   ("computer_find", "find the element by its name instead of its old reference")],
    "element_missing": [("computer_find", "search for the element by its visible name"),
                        ("computer_screenshot", "take a screenshot and click by position as a last resort"),
                        ("computer_key", "use the keyboard shortcut for the action instead")],
    "window_gone": [("computer_observe", "list the open windows and pick the right one"),
                    ("computer_launch", "open the app again")],
    "app_missing": [("computer_launch", "pick one of the installed apps Atlas suggested"),
                    ("browser_open", "use the web version in Atlas's browser instead")],
    "input_blocked": [("", "stop and tell the user: Windows won't let Atlas type into that window")],
    "brain_busy": [("", "wait a few seconds and try once more, or continue with what you have")],
    "no_network": [("", "try once more; if it fails again, tell the user the service didn't answer")],
    "not_found": [("fs_search", "search for it by a shorter or different name"),
                  ("recall", "check memory for the right name or place"),
                  ("", "ask the user which one they meant")],
    "bad_input": [("", "fix the arguments as the error says and try again")],
    "blocked_by_policy": [("", "don't try to get around it; explain the limit to the user")],
    "needs_approval": [("", "wait for the user's decision; don't retry without it")],
    "unknown": [("", "observe the current state before trying something different")],
}

# Kinds where a repeat of the same action can't help, so the model is told not to repeat it.
NO_REPEAT = {"ui_changed", "element_missing", "window_gone", "app_missing", "blocked_by_policy", "needs_approval", "input_blocked", "bad_input"}


@dataclass
class Situation:
    kind: str
    reason: str
    alternatives: list[str] = field(default_factory=list)
    repeat_ok: bool = False

    def note(self) -> str:
        steps = " ".join(f"{i}) {a}." for i, a in enumerate(self.alternatives, 1))
        head = f"SITUATION: {self.kind.replace('_', ' ')}: {self.reason}."
        tail = " Repeating the identical action won't help." if not self.repeat_ok else ""
        return f"{head}{tail} Safe next steps: {steps}" if steps else head + tail

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "reason": self.reason, "alternatives": self.alternatives, "repeat_ok": self.repeat_ok}


def classify(tool: str, output: str, available: set[str] | None = None) -> Situation:
    """Name the failure and the allowed alternatives. `available` limits suggestions to tools Atlas has."""
    text = output or ""
    kind, reason = "unknown", "the step failed for a reason Atlas couldn't name"
    for k, rx, why in RULES:
        if rx.search(text):
            kind, reason = k, why
            break
    alts = []
    for need, step in ALTERNATIVES.get(kind, ALTERNATIVES["unknown"]):
        if need and available is not None and need not in available:
            continue
        if need == tool and kind not in ("app_missing",):
            continue  # don't suggest the tool that just failed in the same way
        alts.append(step)
    if not alts:
        alts = ["tell the user what blocked this step and ask how to go on"]
    return Situation(kind, reason, alts[:3], kind not in NO_REPEAT)


def black_box(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """One timeline for a task: every action, its evidence, each failure's situation, and recoveries.

    A failure counts as recovered when a later action in the same area (tool category) succeeds.
    """
    timeline: list[dict[str, Any]] = []
    open_failures: dict[str, dict[str, Any]] = {}
    counts = {"actions": 0, "failures": 0, "recovered": 0, "blocked": 0, "screenshots": 0}
    for s in steps:
        kind, payload = s.get("kind"), s.get("payload") or {}
        if kind == "situation":
            if timeline and timeline[-1].get("type") == "action" and not timeline[-1]["ok"]:
                timeline[-1]["situation"] = payload
            continue
        if kind == "tool":
            counts["actions"] += 1
            area = payload.get("category") or "other"
            item = {"type": "action", "at": s.get("created_at"), "summary": s.get("summary", ""), "ok": bool(payload.get("ok")),
                    "area": area, "evidence": {k: payload[k] for k in ("screenshot_id", "verified", "changes", "window") if k in payload},
                    "output": (payload.get("output") or "")[:300]}
            if item["evidence"].get("screenshot_id"):
                counts["screenshots"] += 1
            if item["ok"] and area in open_failures:
                fail = open_failures.pop(area)
                fail["recovered_by"] = item["summary"]
                item["recovery"] = True
                counts["recovered"] += 1
            elif not item["ok"]:
                counts["failures"] += 1
                open_failures[area] = item
            timeline.append(item)
        elif kind in ("tool_blocked", "tool_denied", "approval_requested", "think", "verify", "finish", "error", "limit", "cancel"):
            if kind == "tool_blocked":
                counts["blocked"] += 1
            timeline.append({"type": kind, "at": s.get("created_at"), "summary": s.get("summary", "")})
    return {"timeline": timeline, "counts": counts, "unrecovered": len(open_failures)}
