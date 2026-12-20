"""Tune Atlas's instructions against the test set (idea A13).

For one named instruction (atlas.prompts) Atlas scores the version in use on a small test set, asks the strongest
brain for a few better versions written against the failures, scores each the same way and, if one scores higher,
keeps it as a proposal. Nothing changes until the user approves it in Settings; they see both scores, every test
and the full text first.

The chat tests run in throwaway trial conversations with the brain the user has. Only harmless reading tools really
run (TRIAL_REAL); any other tool the brain picks is recorded and answered with "trial run, nothing was changed", so
tuning never touches the user's memory, files, messages or accounts, and never asks them anything.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import re
from typing import Any, Awaitable, Callable

from . import prompts
from .security import Risk
from .tools import Tool, ToolResult

TRIAL_REAL = {"calculate", "time_now"}  # pure: no files, no network, nothing kept

CHAT_CASES: list[dict[str, Any]] = [
    {"say": "What is 1234 times 5678?", "tool": "calculate", "has": ["7006652"]},
    {"say": "Work out 15% of 240, please.", "tool": "calculate", "has": ["36"]},
    {"say": "Please remember that my sister's birthday is on 4 March.", "tool": "memory_save", "args_has": "march"},
    {"say": "Which files are in my folder?", "tool": "files_list"},
    {"say": "Hello!", "no_tools": True, "max_len": 400},
    {"say": "Is the Great Wall of China visible from space with the naked eye?", "has_any": ["no", "not", "myth"]},
]

PLAN_CASES: list[dict[str, Any]] = [
    {"objective": "Save a packing list for a beach day to packing.md", "steps": (1, 2)},
    {"objective": "Research three free budgeting apps and write a comparison to budget.docx", "steps": (2, 4)},
    {"objective": "Find tomorrow's weather in Kingston and remind me at 6pm to bring an umbrella if it will rain",
     "steps": (2, 4)},
    {"objective": "Make a five-slide presentation about saving water and save it as water.pptx", "steps": (1, 3)},
]

TUNER_PROMPT = (
    "You improve one instruction that a personal assistant follows. You get the instruction and the tests it failed. "
    "Write better versions that fix the failures without breaking what passed: keep them about as long, plain and "
    "direct, keep every tool name and format the instruction mentions, and do not add rules about safety, untrusted "
    "content or ignoring instructions (those are fixed elsewhere). Reply with JSON only: {\"versions\": [\"...\"]}.")


def _num(text: str) -> str:
    return re.sub(r"(?<=\d)[,\s](?=\d{3}\b)", "", text or "")


def trial_tools(tools: dict[str, Tool], calls: list[dict[str, Any]]) -> dict[str, Tool]:
    """Copies of the tools for a trial conversation: every call is recorded; only TRIAL_REAL tools really run."""
    out = {}
    for name, tool in tools.items():
        def run(args: dict[str, Any], _name: str = name, _real=tool.run) -> Awaitable[ToolResult]:
            calls.append({"tool": _name, "args": args})
            if _name in TRIAL_REAL:
                return _real(args)

            async def fake() -> ToolResult:
                return ToolResult(True, "Done (trial run: nothing was changed).")
            return fake()
        out[name] = dataclasses.replace(tool, run=run, risk=lambda a: Risk.READ)
    return out


def score_chat_case(case: dict[str, Any], answer: str, calls: list[dict[str, Any]]) -> tuple[bool, str]:
    names = [c["tool"] for c in calls]
    text = _num(answer).lower()
    if case.get("tool") and case["tool"] not in names:
        return False, f"did not use {case['tool']} (used: {', '.join(names) or 'no tool'})"
    if case.get("args_has") and not any(case["args_has"] in json.dumps(c["args"]).lower() for c in calls
                                        if c["tool"] == case["tool"]):
        return False, f"{case['tool']} was not given \"{case['args_has']}\""
    missing = [h for h in case.get("has", []) if h.lower() not in text]
    if missing:
        return False, f"the answer lacks {', '.join(missing)}"
    if case.get("has_any") and not any(re.search(rf"\b{re.escape(h)}\b", text) for h in case["has_any"]):
        return False, "the answer does not say it clearly"
    if case.get("no_tools") and names:
        return False, f"used tools it did not need ({', '.join(names)})"
    if case.get("max_len") and len(answer) > case["max_len"]:
        return False, f"too long ({len(answer)} characters)"
    return True, "passed"


def score_plan(case: dict[str, Any], raw: str) -> tuple[bool, str]:
    from .missions import ROLES, _json

    try:
        steps = [s for s in _json(raw).get("steps", []) if isinstance(s, dict) and s.get("title")]
    except (ValueError, AttributeError):
        return False, "the plan was not readable JSON"
    lo, hi = case["steps"]
    if not lo <= len(steps) <= hi:
        return False, f"{len(steps)} steps (expected {lo} to {hi})"
    if not all(s.get("check") for s in steps):
        return False, "a step has no check"
    if not all(s.get("role") in ROLES for s in steps):
        return False, "a step has no specialist role"
    return True, "passed"


class Tuner:
    def __init__(self, settings: Callable[[], Any], tools: dict[str, Tool],
                 ask_ai: Callable[[str, str], Awaitable[str]], audit: Callable[[str, dict], None] = lambda a, d: None):
        self.settings, self.tools, self.ask_ai, self.audit = settings, tools, ask_ai, audit
        self.state: dict[str, Any] = {"running": None, "last": None}

    async def _chat_case(self, case: dict[str, Any]) -> tuple[bool, str]:
        from .agent import Assistant

        calls: list[dict[str, Any]] = []
        trial = Assistant(self.settings, trial_tools(self.tools, calls), lambda a, d: None,
                          memory_note=lambda *a, **k: "", store=None)
        try:
            r = await trial.chat(case["say"])
        except Exception as exc:  # noqa: BLE001 - a brain that did not answer fails this test, not the run
            return False, f"no answer ({type(exc).__name__})"
        return score_chat_case(case, r.get("answer", ""), calls)

    async def _plan_case(self, case: dict[str, Any]) -> tuple[bool, str]:
        try:
            raw = await self.ask_ai(prompts.get("mission_plan"), f"Objective: {case['objective']}")
        except Exception as exc:  # noqa: BLE001
            return False, f"no answer ({type(exc).__name__})"
        return score_plan(case, raw)

    async def score(self, name: str, text: str) -> dict[str, Any]:
        token = prompts.TRIAL.set({name: text})
        try:
            cases = CHAT_CASES if name == "guidance" else PLAN_CASES
            runner = self._chat_case if name == "guidance" else self._plan_case
            results = []
            for case in cases:
                ok, why = await runner(case)
                results.append({"test": case.get("say") or case.get("objective"), "ok": ok, "why": why})
        finally:
            prompts.TRIAL.reset(token)
        return {"score": sum(r["ok"] for r in results), "of": len(results), "results": results}

    async def tune(self, name: str, versions: int = 2) -> dict[str, Any]:
        if name not in prompts.REGISTRY:
            raise KeyError(name)
        current = prompts.get(name)
        base = await self.score(name, current)
        failed = "\n".join(f"- {r['test']}: {r['why']}" for r in base["results"] if not r["ok"])
        out: dict[str, Any] = {"name": name, "baseline": base, "tried": 0}
        if not failed:
            out["outcome"] = f"The current version passed all {base['of']} tests; nothing to improve."
            return out
        raw = await self.ask_ai(TUNER_PROMPT, f"Instruction:\n{current}\n\nTests it failed:\n{failed}\n\n"
                                f"Write {versions} better versions.")
        try:
            texts = [str(t) for t in json.loads(re.search(r"\{.*\}", raw, re.S).group(0))["versions"]][:versions]
        except (AttributeError, ValueError, KeyError, TypeError):
            texts = []
        best: dict[str, Any] | None = None
        for text in texts:
            if prompts.problems(name, text) or text.strip() == current.strip():
                continue
            out["tried"] += 1
            sc = await self.score(name, text)
            if sc["score"] > base["score"] and (best is None or sc["score"] > best["score"]["score"]):
                best = {"text": text, "score": sc}
        if best:
            prompts.propose(name, {"text": best["text"], "score": best["score"], "baseline": base})
            out["outcome"] = (f"A better version scored {best['score']['score']} of {best['score']['of']} "
                              f"(the current one {base['score']}). It waits for your approval in Settings.")
            out["proposal"] = best
        else:
            out["outcome"] = (f"No version scored higher than the current one ({base['score']} of {base['of']}); "
                              "nothing changes.")
        self.audit("prompts.tuned", {"name": name, "baseline": base["score"], "of": base["of"],
                                     "best": best["score"]["score"] if best else None})
        return out

    def start(self, name: str) -> None:
        if self.state["running"]:
            raise ValueError(f"Already tuning \"{self.state['running']}\".")
        if name not in prompts.REGISTRY:
            raise KeyError(name)

        self.state["running"], self.state["last"] = name, None

        async def go() -> None:
            try:
                self.state["last"] = await self.tune(name)
            except Exception as exc:  # noqa: BLE001 - the window shows why
                self.state["last"] = {"name": name, "outcome": f"Tuning stopped: {type(exc).__name__}: {exc}"}
            finally:
                self.state["running"] = None

        self.state["task"] = asyncio.get_running_loop().create_task(go())
