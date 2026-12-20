"""The Mission Director: one objective in, a plan, the work, a check and a report with evidence out.

1. Plan: the strongest brain breaks the objective into 2-8 concrete steps, each with how to tell it is done.
2. Work: each step runs as its own small task with all of Atlas's tools; anything sensitive still asks the user.
3. Check and recover: a step that fails is retried (twice at most) with what went wrong, so a different approach is
   tried; a step that still fails gets a new plan for the rest (twice at most). If it still fails, Atlas checks
   whether the objective is met anyway (only when it can confirm that itself) and otherwise stops rather than
   pretending.
4. Verify and report: a reviewer reads the objective, every step's result and the real files, and Atlas checks the
   facts it can itself (the files the objective names exist, are not empty and are not garbled). When the check finds
   something missing, Atlas plans the missing work and checks again. The report (steps, results, tools used, verdict)
   is saved in Atlas's folder under Missions.

Missions are saved after every change, so after a restart an interrupted mission can be resumed from its next step.
Several missions can run at once.

A mission is a tree: steps that do not need the step before them run at the same time (up to MAX_PARALLEL), and a
big part of a big objective can run as a child mission of its own (one level deep) with its own plan, checks and
report; the parent step waits for it and is done when the child is. Stopping a mission stops its children.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import unicodedata
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable

from . import builtin, prompts
from .config import write_private

PLAN_PROMPT = (
    "You plan missions for a personal assistant that can use tools: web search and reading pages, files and documents "
    "in its own folder (Word, Excel, PowerPoint, PDF), reminders, memory, a calculator, system diagnosis, and "
    "operating Windows apps. Break the objective into concrete steps that build on each other: as few as it really "
    "needs (a simple task is one step, a big objective up to 8). Prefer the most direct tool: to create or change files, "
    "documents or spreadsheets use the file and document tools, not an app with typing; operate apps only when the "
    "objective is about the app itself. Give each "
    "step the specialist best suited to it: researcher (web and reading), writer (documents and files), operator "
    "(apps, windows, keyboard, the computer), analyst (files, numbers, comparisons) or editor (video, audio, captions). Reply with JSON only, no prose: "
    "{\"steps\": [{\"title\": \"what to do\", \"check\": \"how to tell it is done\", \"role\": \"researcher\"}]}. "
    "Example: the objective 'Save a packing list for a beach day to packing.md' is one step: {\"steps\": [{\"title\": "
    "\"Write packing.md with a short packing list for a beach day, one item per line, using the file tool\", "
    "\"check\": \"packing.md exists and lists the items\", \"role\": \"writer\"}]}. Do not add steps that only open, "
    "show or re-check what a step already did. Optional, for big objectives only: add \"parallel\": true to a step "
    "that does not need the step before it (they then run at the same time), and \"sub\": true to a large part that "
    "is a whole task of its own (it becomes a smaller mission with its own plan).")

prompts.register("mission_plan", PLAN_PROMPT, "How Atlas breaks a mission into steps.", must=("JSON", "steps", "title", "check"))
ROLES = {"researcher", "writer", "operator", "analyst", "editor"}

JUDGE_PROMPT = (
    "You compare two plans for the same objective and choose the one more likely to get it fully done: every part of "
    "the objective covered, the most direct tools, no wasted or risky steps, fewer steps when both are complete. "
    "Reply with JSON only: {\"choice\": \"A\" or \"B\", \"why\": \"one short sentence\"}.")
COMPARE_FROM = 3  # plans with at least this many steps are compared with a second plan before work starts


class OverBudget(Exception):
    def __init__(self, used: int, budget: int):
        super().__init__(f"{used} of {budget} tokens")
        self.used, self.budget = used, budget

STEP_PROMPT = (
    "You are carrying out one step of a mission. Use your tools to do the work for real; never claim something was "
    "done unless a tool did it. Save files at the top of Atlas's folder unless the objective names a folder. When "
    "finished, end your reply with a line 'RESULT: <what was done, with file names, "
    "numbers or facts>'. If the step cannot be done, end with 'FAILED: <why>'.")

VERIFY_PROMPT = (
    "You verify missions. Read the objective, the real files as Atlas found them, and what each step reported. First "
    "list every requirement of the objective (what, how many, where, in what form) and whether the real result meets "
    "it. Reply with JSON only: {\"requirements\": [{\"requirement\": \"...\", \"met\": true or false}], "
    "\"complete\": true or false, \"verdict\": \"one or two sentences\", \"missing\": [\"...\"]}. Complete means "
    "every requirement is met. "
    "The real files are the truth about the files: if a file the objective asks for exists with the right contents, "
    "that part is achieved, whatever any step said; if it is missing or wrong, it is not achieved, whatever any step "
    "claimed. Judge the result, not the process: attempts that failed along the way do not matter when the result "
    "meets the objective. For the rest, say complete only if the results show it was achieved; a step that only "
    "claims success without a tool doing the work does not count.")

MAX_RETRIES = 2
MAX_REPLANS = 2  # new plans after a step fails every attempt, or after the check finds work missing
MAX_PARALLEL = 3  # steps of one mission running at the same time
NAMED_FILE = re.compile(r"\b[\w-]+\.(?:txt|md|csv|json|docx|xlsx|pptx|pdf|ics|html)\b", re.I)
TEXT_FILES = {".txt", ".md", ".csv", ".json", ".ics", ".html"}
# A request that asks for another language or alphabet may rightly get text Atlas cannot compare with the request.
OTHER_LANGUAGE = re.compile(
    r"translat|language|alphabet|unicode|emoji|\b(arabic|chinese|mandarin|cantonese|japanese|korean|thai|hindi|hebrew|"
    r"greek|russian|ukrainian|bulgarian|serbian|cyrillic|bengali|tamil|telugu|urdu|persian|farsi|amharic|georgian|"
    r"armenian|khmer|lao|burmese|sinhala|nepali|punjabi|gujarati|marathi|kannada|malayalam)\b", re.I)
TOOL_CALL_TEXT = re.compile(r"\b(calculate|files_write|files_read|files_move|web_search|web_read|memory_save|doc_word|"
                            r"doc_slides|doc_sheet|doc_pdf|reminder_add|calendar_add|keyboard_type|app_open)\s*\(\s*\w+\s*=")
RARE_BUT_FINE = set("ȘșȚțǍǎǏǐǑǒǓǔǕǖǗǘǙǚǛǜ")
TYPOGRAPHY = set("–—‘’‚“”„•…°©®™€£¥¢×÷±·§¶†‡′″¿¡")  # marks English text uses; anything else stuck to letters is junk
# The check's own words saying the objective was not reached, whatever its "complete" field says.
SAYS_NOT_DONE = re.compile(r"\bnot\s+(?:been\s+)?(?:fully\s+|entirely\s+|completely\s+|yet\s+)?(?:achieved|complete|"
                           r"completed|met|done|fulfilled|accomplished|finished)\b|\bincomplete\b|\b(?:partially|partly)\b", re.I)
WRITE_TOOLS = {"files_write", "doc_word", "doc_pdf", "doc_sheet", "doc_slides", "files_move", "message_draft",
               "calendar_export", "files_restore"}


def _garbled(text: str, objective: str) -> bool:
    """Text in a different alphabet from an English request (for example Thai letters for a list of fruits) is what a
    small model produces when it goes wrong. Requests in another language, or asking for one, are not judged."""
    if any(unicodedata.category(c) == "Cc" and c not in "\t\n\r" for c in text):
        return True  # invisible control characters, such as a stray \x11 before each line
    if "untrusted_content" in text:
        return True  # Atlas's own wrapper around tool results, copied into the file instead of the content
    if TOOL_CALL_TEXT.search(text):
        return True  # a tool call written into the file ('calculate(expression="apple'), not the content
    if re.search(r"\\u[0-9a-fA-F]{4}", text) and not re.search(r"\.(json|html?)\b", objective, re.I):
        return True  # an escape written out as text ("\u00a4pple"): a line break or letter the model garbled
    for word in re.findall(r"[^\W\d_]{2,}", text):  # one word in two alphabets, such as "Аpple" with a Cyrillic А
        scripts = {unicodedata.name(c, "?").split(" ")[0] for c in word}
        if "LATIN" in scripts and scripts & {"CYRILLIC", "GREEK", "ARMENIAN", "THAI", "ARABIC", "HEBREW"}:
            return True
    if any(x.startswith("\xa0") for x in text.splitlines()):
        return True  # a line starting with a no-break space: a line break the model wrote as a garbled escape
    if not objective.isascii() or OTHER_LANGUAGE.search(objective):
        return False
    for line in text.splitlines():  # "© apples": a symbol where the line break should be, then the item
        if re.match(r"[¤¦¨«¬¯´¸]|[©®]\s*[a-z]", line):
            return True
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 3:
        return False
    foreign = sum(1 for c in letters if not unicodedata.name(c, "").startswith("LATIN"))
    if foreign / len(letters) > 0.3:
        return True
    # rare letters English text never uses, such as a stray "Ʋ" line (Romanian and pinyin letters are fine)
    if any(0x180 <= ord(c) <= 0x24F and c not in RARE_BUT_FINE for c in letters):
        return True
    # stray symbols stuck to letters, such as "¦ntara" or "¨ananas«strawberries", where a small model's line breaks
    # came out as junk; common typographic marks are fine
    for i, c in enumerate(text):
        if ord(c) > 127 and not c.isalnum() and not c.isspace() and c not in TYPOGRAPHY:
            near = text[max(i - 1, 0):i] + text[i + 1:i + 2]
            if any(x.isalpha() for x in near):
                return True
    return False


# Step titles that change something, so a tool must have done them (thinking steps such as "choose" need none)
ACTS = re.compile(r"\b(create|write|save|add|append|type|delete|remove|move|rename|edit|update|change|send|email|"
                  r"install|uninstall|copy|download|fill|press|click|schedule|book|draft|export|record|remember|store|"
                  r"put|insert|replace|close|start|launch|run)\b", re.I)
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20}


def _lines_wanted(objective: str) -> int:
    """"Lists three fruits, one per line" asks for at least three lines: a count Atlas can check itself."""
    m = re.search(r"\b(\d{1,3}|" + "|".join(NUMBER_WORDS) + r")\s+[\w .-]{1,40}?,?\s+(?:one|each)\s+(?:per|on (?:a|its "
                  r"own)) line\b", objective, re.I)
    if not m or len(set(NAMED_FILE.findall(objective))) != 1:  # with several files, which one is meant is unclear
        return 0
    n = m.group(1).lower()
    return int(n) if n.isdigit() else NUMBER_WORDS[n]


def _exists(rel: str, body: str) -> str:
    """How a file is shown to the check. For text files Atlas counts the lines itself: small models miscount
    (a real one said three fruits were four)."""
    if Path(rel).suffix.lower() in TEXT_FILES:
        n = len([x for x in body.splitlines() if x.strip()])
        return f"exists ({n} non-empty line{'' if n == 1 else 's'}, counted by Atlas), it contains:\n{body.strip()[:600]}"
    return f"exists, it contains:\n{body.strip()[:600]}"


def _json(text: str) -> Any:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON")
    return json.loads(m.group(0))


class Missions:
    def __init__(self, folder: Path, ask_ai: Callable[[str, str], Awaitable[str]],
                 work: Callable[..., Awaitable[tuple[str, list[dict[str, Any]]]]],
                 audit: Callable[[str, dict], None] = lambda a, d: None, hints: Callable[[], str] = lambda: "",
                 spent: Callable[[dict[str, Any]], int] = lambda m: 0, budget: Callable[[], int] = lambda: 0):
        self.hints = hints
        self.spent, self.default_budget = spent, budget  # a token budget for every mission (0 = none)
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.ask_ai, self.work, self.audit = ask_ai, work, audit
        self.tasks: dict[str, asyncio.Task] = {}
        for m in self.all():  # anything that was running when Atlas stopped is now interrupted
            if m["status"] in ("planning", "running", "verifying"):
                m["status"] = "interrupted"
                self.save(m)

    # ------------------------------------------------------------------ storage
    def _path(self, mid: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{12}", mid or ""):
            raise KeyError(mid)
        return self.folder / f"{mid}.json"

    def get(self, mid: str) -> dict[str, Any]:
        try:
            return json.loads(self._path(mid).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise KeyError(mid) from exc

    def all(self) -> list[dict[str, Any]]:
        out = []
        for p in self.folder.glob("*.json"):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return sorted(out, key=lambda m: -m["created"])

    def save(self, m: dict[str, Any]) -> None:
        m["updated"] = time.time()
        write_private(self._path(m["id"]), json.dumps(m, indent=1))

    # ------------------------------------------------------------------ control
    def start(self, objective: str, note: str = "", budget: int | None = None, parent: str = "",
              launch: bool = True) -> dict[str, Any]:
        objective = " ".join(objective.split())[:2000]
        if not objective:
            raise ValueError("What should the mission achieve?")
        m = {"id": uuid.uuid4().hex[:12], "objective": objective, "status": "planning", "steps": [], "log": [],
             "verdict": None, "report": None, "created": time.time(), "updated": time.time(),
             "budget": int(budget if budget is not None else self.default_budget() or 0)}
        if parent:
            m["parent"] = parent
        if note:
            self._log(m, note)
        self.save(m)
        self.audit("mission.started", {"id": m["id"], "objective": objective, **({"parent": parent} if parent else {})})
        if launch:
            self._launch(m["id"])
        return m

    def _launch(self, mid: str) -> None:
        self.tasks[mid] = asyncio.get_running_loop().create_task(self._run(mid))

    def resume(self, mid: str) -> dict[str, Any]:
        m = self.get(mid)
        if mid in self.tasks and not self.tasks[mid].done():
            return m
        if m["status"] not in ("interrupted", "stopped", "failed"):
            raise ValueError(f"A {m['status']} mission cannot be resumed.")
        if m.get("parent"):
            raise ValueError("This mission is part of a bigger one: resume that mission instead.")
        self.resume_record(m)
        self._launch(mid)
        return m

    def stop(self, mid: str) -> dict[str, Any]:
        t = self.tasks.get(mid)
        if t and not t.done():
            t.cancel()
        m = self.get(mid)
        for cid in m.get("children", []):  # the child missions are part of this one
            try:
                self.stop(cid)
            except KeyError:
                pass
        if m["status"] not in ("done", "failed"):
            m["status"] = "stopped"
            self._log(m, "Stopped by the user.")
            self.save(m)
        return m

    def _log(self, m: dict[str, Any], text: str) -> None:
        m["log"].append({"at": time.time(), "text": text})
        m["log"] = m["log"][-200:]

    # ------------------------------------------------------------------ the work
    async def _run(self, mid: str) -> None:
        from .usage import TASK

        m = self.get(mid)
        TASK.set(f"mission {mid}: {m['objective'][:60]}")  # AI use is counted for this mission (its own task)
        try:
            if not m["steps"]:
                await self._plan(m)
            while True:
                m["status"] = "running"
                self.save(m)
                stuck = await self._work_through(m)
                m["status"] = "verifying"
                self.save(m)
                if stuck:
                    self._log(m, f"Step {stuck['n']} failed after {stuck['attempts']} attempts; checking whether the "
                                 "objective is met anyway.")
                if stuck or not (m.get("verdict") or {}).get("complete"):  # not already confirmed after an early check
                    await self._verify(m, stuck)
                if m["verdict"]["complete"]:
                    m["status"] = "done"
                    break
                if stuck or m.get("replans", 0) >= MAX_REPLANS or not await self._recover(m):
                    m["status"] = "failed"
                    if stuck:
                        self._log(m, f"Step {stuck['n']} could not be done; the mission stops here.")
                    break
            self._report(m)
            self.save(m)
            self.audit("mission.finished", {"id": mid, "status": m["status"], "objective": m["objective"][:200]})
        except asyncio.CancelledError:
            raise
        except OverBudget as exc:
            m["status"] = "stopped"
            self._log(m, f"Stopped: its budget of {exc.budget:,} tokens is spent ({exc.used:,} used). Raise the budget "
                         "and resume it to go on.")
            self._report(m)
            self.save(m)
            self.audit("mission.finished", {"id": mid, "status": "stopped", "objective": m["objective"][:200],
                                            "why": "budget"})
        except Exception as exc:  # noqa: BLE001 - the mission records why it stopped
            m["status"] = "failed"
            self._log(m, f"Stopped by an error: {type(exc).__name__}: {exc}")
            self._report(m)
            self.save(m)

    def _group(self, m: dict[str, Any], i: int) -> list[dict[str, Any]]:
        """The step at i and the pending steps right after it that said they do not need the step before them."""
        group = [m["steps"][i]]
        for st in m["steps"][i + 1:]:
            if len(group) >= MAX_PARALLEL or st["status"] != "pending" or not st.get("parallel"):
                break
            group.append(st)
        return group

    async def _work_through(self, m: dict[str, Any]) -> dict[str, Any] | None:
        """Do every step not yet done. Returns the step that could not be done, even after new plans, if any."""
        i = 0
        while i < len(m["steps"]):
            st = m["steps"][i]
            if st["status"] in ("done", "replaced", "skipped"):
                i += 1
                continue
            used = self.spent(m)
            if m.get("budget") and used >= m["budget"]:  # the mission's budget is spent: stop before the next step
                raise OverBudget(used, m["budget"])
            group = self._group(m, i)
            i += len(group)
            if len(group) > 1:
                self._log(m, f"Steps {', '.join(str(x['n']) for x in group)} run at the same time.")
                oks = await asyncio.gather(*(self._do_step(m, x) for x in group))
                failed = [x for x, ok in zip(group, oks) if not ok]
                if not failed:
                    if await self._met_early(m, group[-1]):
                        return None
                    continue
                st = failed[0]
                i = m["steps"].index(st) + 1
            elif await self._do_step(m, st):
                if await self._met_early(m, st):
                    return None
                continue
            if m.get("replans", 0) < MAX_REPLANS and await self._replan(m, st):
                continue  # the new steps come right after the failed one
            return st
        return None

    async def _met_early(self, m: dict[str, Any], st: dict[str, Any]) -> bool:
        """After a step that wrote a file the objective names, check whether the objective is already met: small
        models plan extra steps (add more lines, open the file, re-check it) that can spoil finished work."""
        rest = [x for x in m["steps"] if x["status"] == "pending"]
        wrote = any(u.get("ok") and u["tool"] in WRITE_TOOLS for u in st["tools"])
        if not rest or not wrote or not NAMED_FILE.search(m["objective"]) or self._facts(m):
            return False
        await self._verify(m)
        if not m["verdict"]["complete"]:
            m["verdict"] = None
            return False
        for x in rest:
            x["status"] = "skipped"
        self._log(m, f"The objective is met after step {st['n']}; the {len(rest)} remaining step"
                     f"{'s are' if len(rest) != 1 else ' is'} not needed.")
        self.save(m)
        return True

    async def _recover(self, m: dict[str, Any]) -> bool:
        """Verify, then recover: the check found the objective not met, so plan only the work that is missing."""
        m["replans"] = m.get("replans", 0) + 1
        v = m["verdict"]
        missing = "\n".join(f"- {x}" for x in v.get("missing") or []) or f"- {v['verdict']}"
        self._log(m, f"The check found the objective not met; planning the missing work (new plan {m['replans']}).")
        done = "\n".join(f"- {x['title']}: {x['result']}" for x in m["steps"] if x["status"] == "done") or "(nothing yet)"
        raw = await self.ask_ai(prompts.get("mission_plan"), f"Objective: {m['objective']}\n\nSteps that ran:\n{done}\n\nA check of the "
                                f"real result found this missing or wrong, so plan only the work that fixes it:\n{missing}")
        steps = self._parse_steps(raw)
        if not steps:
            self._log(m, "The new plan could not be read.")
            return False
        new = self._new_steps(steps, max((x["n"] for x in m["steps"]), default=0) + 1)
        m["steps"] += new
        m["verdict"] = None
        self._log(m, f"New plan: {len(new)} steps.")
        self.save(m)
        return True

    async def _plan(self, m: dict[str, Any]) -> None:
        self._log(m, "Planning.")
        hint = self.hints()
        raw = await self.ask_ai(prompts.get("mission_plan"), f"Objective: {m['objective']}" + (f"\n\n{hint}" if hint else ""))
        steps = self._parse_steps(raw)
        if not steps:
            steps = [{"title": m["objective"], "check": "The objective is achieved."}]
            self._log(m, "The plan could not be read, so the mission runs as one step.")
        elif len(steps) >= COMPARE_FROM:
            steps = await self._compare(m, steps, hint)
        m["steps"] = self._new_steps(steps, 1)
        self._log(m, f"Plan: {len(m['steps'])} steps.")
        self.save(m)

    async def _compare(self, m: dict[str, Any], first: list[dict[str, Any]], hint: str) -> list[dict[str, Any]]:
        """A bigger mission: ask for a second, different plan and keep the better of the two."""
        def listing(steps: list[dict[str, Any]]) -> str:
            return "\n".join(f"{i}. {st['title']}" for i, st in enumerate(steps, 1))

        try:
            raw = await self.ask_ai(prompts.get("mission_plan"), f"Objective: {m['objective']}" + (f"\n\n{hint}" if hint else "")
                                    + f"\n\nAnother planner proposed:\n{listing(first)}\n\nPropose a different plan "
                                    "that is simpler or more reliable, as JSON.")
        except Exception:  # noqa: BLE001 - a second opinion is a bonus; the first plan stands
            return first
        other = self._parse_steps(raw)
        if not other or [st["title"] for st in other] == [st["title"] for st in first]:
            return first
        choice, why = "", ""
        try:
            verdict = _json(await self.ask_ai(JUDGE_PROMPT, f"Objective: {m['objective']}\n\nPlan A:\n{listing(first)}"
                                              f"\n\nPlan B:\n{listing(other)}"))
            choice = str(verdict.get("choice", "")).strip().upper()[:1]
            why = str(verdict.get("why", "")).strip()[:200]
        except Exception:  # noqa: BLE001 - an unreadable judgement falls back to the plain rule below
            pass
        if choice not in ("A", "B"):
            choice, why = ("B", "it needs fewer steps") if len(other) < len(first) else ("A", "it was first and is no longer")
        chosen, dropped = (first, other) if choice == "A" else (other, first)
        m["plans_compared"] = {"chosen": choice, "why": why, "other": [st["title"] for st in dropped]}
        self._log(m, f"Compared two plans and chose {'the first' if choice == 'A' else 'the second'}"
                  + (f": {why}" if why else "") + ".")
        return chosen

    def _parse_steps(self, raw: str) -> list[dict[str, Any]]:
        try:
            return [s for s in _json(raw).get("steps", []) if isinstance(s, dict) and s.get("title")][:8]
        except (ValueError, AttributeError):
            return []

    def _new_steps(self, steps: list[dict[str, Any]], first: int) -> list[dict[str, Any]]:
        return [{"n": i, "title": str(s["title"])[:300], "check": str(s.get("check", ""))[:300],
                 "role": s.get("role") if s.get("role") in ROLES else "generalist",
                 "status": "pending", "attempts": 0, "result": None, "tools": [],
                 **({"parallel": True} if s.get("parallel") is True and i > first else {}),
                 **({"sub": True} if s.get("sub") is True else {})}
                for i, s in enumerate(steps, first)]

    async def _replan(self, m: dict[str, Any], failed: dict[str, Any]) -> bool:
        """Adaptive planning: when a step fails every attempt, make a new plan for the rest that avoids what failed."""
        m["replans"] = m.get("replans", 0) + 1
        self._log(m, f"Step {failed['n']} failed; making a new plan for the rest (new plan {m['replans']}).")
        done = "\n".join(f"- {x['title']}: {x['result']}" for x in m["steps"] if x["status"] == "done") or "(nothing yet)"
        tried = "\n".join(f"- {x['title']}: {x['result']}" for x in m["steps"] if x["status"] in ("failed", "replaced"))
        raw = await self.ask_ai(prompts.get("mission_plan"), f"Objective: {m['objective']}\n\nAlready done:\n{done}\n\nThese steps failed, "
                                f"so do not plan them again; reach the objective another way:\n{tried}")
        steps = self._parse_steps(raw)
        if not steps:
            self._log(m, "The new plan could not be read.")
            return False
        failed["status"] = "replaced"
        at = m["steps"].index(failed) + 1
        rest = [x for x in m["steps"][at:] if x["status"] == "done"]
        new = self._new_steps(steps, max(x["n"] for x in m["steps"]) + 1)
        m["steps"] = m["steps"][:at] + new + rest
        self._log(m, f"New plan: {len(new)} steps.")
        self.save(m)
        return True

    async def _child(self, m: dict[str, Any], st: dict[str, Any]) -> bool:
        """A big step runs as a mission of its own (with its own plan, retries, checks and report); one level deep."""
        st["status"], st["attempts"] = "running", st["attempts"] + 1
        cid = st.get("child")
        child = None
        if cid:
            try:
                child = self.get(cid)
            except KeyError:
                child = None
        if child is None:
            done = "; ".join(f"{x['title']}: {(x['result'] or '')[:200]}" for x in m["steps"] if x["status"] == "done")
            child = self.start(st["title"], note=f"Part of the mission: {m['objective'][:300]}"
                               + (f". Already done: {done[:1500]}" if done else ""), parent=m["id"], launch=False)
            st["child"] = child["id"]
            m.setdefault("children", []).append(child["id"])
        elif child["status"] in ("interrupted", "stopped", "failed"):
            self.resume_record(child)
        self._log(m, f"Step {st['n']} runs as its own mission ({child['id']}): {st['title']}")
        self.save(m)
        if child["status"] != "done":
            await self._run(child["id"])
            child = self.get(child["id"])
        ok = child["status"] == "done"
        verdict = (child.get("verdict") or {}).get("verdict") or child["status"]
        st["status"], st["result"] = ("done" if ok else "failed"), f"Child mission {child['id']} {child['status']}: {verdict}"[:2000]
        for x in child["steps"]:
            st["tools"] += x["tools"]
        self._log(m, f"Step {st['n']} {'done' if ok else 'failed'} (its mission {child['status']}).")
        self.save(m)
        return ok

    def resume_record(self, m: dict[str, Any]) -> None:
        for st in m["steps"]:
            if st["status"] in ("running", "failed"):
                st["status"], st["attempts"] = "pending", 0
        m["status"] = "running" if m["steps"] else "planning"
        self._log(m, "Resumed.")
        self.save(m)

    async def _do_step(self, m: dict[str, Any], st: dict[str, Any]) -> bool:
        if st.get("sub") and not m.get("parent"):
            return await self._child(m, st)
        problem = ""
        while st["attempts"] <= MAX_RETRIES:
            st["attempts"] += 1
            st["status"] = "running"
            self._log(m, f"Step {st['n']} (attempt {st['attempts']}): {st['title']}")
            self.save(m)
            done = "\n".join(f"Step {x['n']} ({x['title']}): {x['result']}" for x in m["steps"] if x["status"] == "done")
            prompt = (f"{STEP_PROMPT}\n\nMission objective: {m['objective']}\n\nFinished steps:\n{done or '(none yet)'}"
                      f"\n\nThis step ({st['n']} of {len(m['steps'])}): {st['title']}\nDone when: {st['check']}")
            if problem:
                prompt += f"\n\nThe last attempt failed: {problem}\nTry a different approach."
            # The specialist tries first; a retry may use any tool, since a different approach often needs one.
            role = st.get("role", "generalist") if st["attempts"] == 1 else "generalist"
            try:
                answer, used = await self.work(prompt, role)
            except Exception as exc:  # noqa: BLE001 - a brain that did not answer is one failed attempt, not the end
                answer, used = f"FAILED: the AI did not answer ({str(exc)[:200]})", []
            st["tools"] += used
            failed_tools = [u["tool"] for u in used if not u.get("ok")]
            res = re.search(r"RESULT:\s*(.+)", answer, re.S)
            fail = re.search(r"FAILED:\s*(.+)", answer, re.S)
            # Some models do the work with tools but leave out the RESULT line: then their answer is the result (the
            # final check still judges it against what really ran). A bare claim with no tool doing anything does not
            # count.
            looks_like_a_call = bool(re.fullmatch(r'\s*(```\w*)?\s*\{\s*"name"\s*:.*\}\s*(```)?\s*', answer, re.S))
            unmarked = not res and not fail and answer.strip() and used and not failed_tools and not looks_like_a_call
            # A step that changes something (create, save, send...) is done only if a tool really did it: small
            # models often report "RESULT: created fruits.txt" with no tool run at all.
            claim_only = ACTS.search(st["title"]) and not any(u.get("ok") for u in used)
            if ((res and not fail) or unmarked) and not claim_only:
                st["status"], st["result"] = "done", (res.group(1) if res else answer).strip()[:2000]
                self._log(m, f"Step {st['n']} done.")
                self.save(m)
                return True
            problem = (fail.group(1).strip() if fail else "The step says it was done, but no tool did it; use a tool to "
                       "really do it." if claim_only and res else "The step did not report a result.")[:500]
            if failed_tools:
                problem += f" (tools that failed or were not allowed: {', '.join(failed_tools)})"
            st["result"] = problem
            self._log(m, f"Step {st['n']} attempt {st['attempts']} failed: {problem}")
        st["status"] = "failed"
        self.save(m)
        return False

    async def _verify(self, m: dict[str, Any], stuck: dict[str, Any] | None = None) -> None:
        self._log(m, "Verifying the result.")

        def describe(s: dict[str, Any]) -> str:
            return (f"Step {s['n']}: {s['title']}\nResult: {s['result']}\nTools that succeeded: "
                    + (", ".join(dict.fromkeys(u["tool"] for u in s["tools"] if u.get("ok"))) or "none"))

        # The result, not the process: only finished steps, with the tools that succeeded. Failed attempts and
        # replaced steps do not change whether the objective is met, and they mislead a small model (a real one
        # failed a correct fruits.txt because "the step to type the fruits failed").
        final = [describe(s) for s in m["steps"] if s["status"] == "done"]
        text = f"Objective: {m['objective']}"
        evidence = self._file_evidence(m)
        if evidence:  # first, so a small model reads the facts before the claims
            text += ("\n\nEvidence checked by Atlas itself, not claimed by any step: the files the tools wrote, as they "
                     "are now (this is the truth about them):\n\n" + evidence)
        text += ("\n\nWhat the finished steps reported (claims, which can be wrong either way):\n\n"
                 + ("\n\n".join(final) or "(no step finished)"))
        raw = await self.ask_ai(VERIFY_PROMPT, text)
        try:
            v = _json(raw)
            m["verdict"] = {"complete": bool(v.get("complete")), "verdict": str(v.get("verdict", ""))[:1000],
                            "missing": [str(x)[:300] for x in v.get("missing", [])][:10]}
            reqs = [r for r in v.get("requirements") or [] if isinstance(r, dict)]
            unmet = [str(r.get("requirement", "a requirement"))[:300] for r in reqs if r.get("met") is not True]
            m["verdict"]["requirements"] = [{"requirement": str(r.get("requirement", ""))[:300],
                                             "met": r.get("met") is True} for r in reqs][:20]
            if unmet and m["verdict"]["complete"]:  # complete only when every requirement the check listed is met
                m["verdict"]["complete"] = False
                m["verdict"]["missing"] = (m["verdict"]["missing"] + [f"Not met: {x}" for x in unmet])[:10]
        except (ValueError, AttributeError):
            m["verdict"] = {"complete": False, "verdict": "The check could not be read, so completion is not confirmed.",
                            "missing": []}
        if m["verdict"]["complete"] and SAYS_NOT_DONE.search(m["verdict"]["verdict"]):
            # a check whose own words say the objective was not reached does not get to call it complete
            m["verdict"] = {"complete": False, "verdict": m["verdict"]["verdict"],
                            "missing": m["verdict"]["missing"] or ["what the check itself says is not achieved"]}
        facts = self._facts(m)
        if facts and m["verdict"]["complete"]:  # Atlas's own check of the facts overrides what the AI concluded
            m["verdict"] = {"complete": False, "missing": facts[:10],
                            "verdict": "Atlas's own check found the work is not finished: " + "; ".join(facts[:3]) + "."}
        if not m["verdict"]["complete"] and not facts and NAMED_FILE.search(m["objective"]) and evidence:
            # the AI said no but every fact Atlas checked says yes: a second, focused look at the files alone, without
            # the steps' claims that can mislead a small model (a real one failed a correct fruits.txt this way)
            second = await self._recheck(m)
            if second is not None:
                m["verdict"] = second
        if stuck and m["verdict"]["complete"]:
            if NAMED_FILE.search(m["objective"]):
                self._log(m, f"Step {stuck['n']} failed, but the objective is met: Atlas confirmed the files it names.")
            else:  # with a step that failed, the AI's word alone is not enough
                m["verdict"] = {"complete": False, "missing": [stuck["title"]],
                                "verdict": f"Step {stuck['n']} ({stuck['title']}) could not be done, and Atlas has no "
                                           "facts of its own to confirm the objective was met anyway."}
        self._log(m, ("Verified complete: " if m["verdict"]["complete"] else "Not complete: ") + m["verdict"]["verdict"])

    async def _recheck(self, m: dict[str, Any]) -> dict[str, Any] | None:
        root = builtin.workspace()
        shown = []
        for name in dict.fromkeys(NAMED_FILE.findall(m["objective"])):
            hits = [p for p in root.rglob(name) if p.is_file()]
            body = self._text_of(max(hits, key=lambda p: p.stat().st_mtime)) if hits else None
            if body is None:
                return None  # a file Atlas cannot read: no second look
            shown.append(f"=== {name} ===\n{body[:4000]}")
        try:
            v = _json(await self.ask_ai(VERIFY_PROMPT, f"Objective: {m['objective']}\n\nThe files the objective names, "
                                        "exactly as Atlas read them from disk just now (nothing else matters):\n\n"
                                        + "\n\n".join(shown) + "\n\nJudge only whether these files meet the objective."))
        except (ValueError, AttributeError, Exception):  # noqa: BLE001 - no second opinion: the first one stands
            return None
        reqs = [r for r in v.get("requirements") or [] if isinstance(r, dict)]
        verdict = str(v.get("verdict", ""))[:1000]
        if not v.get("complete") or any(r.get("met") is not True for r in reqs) or SAYS_NOT_DONE.search(verdict):
            return None
        self._log(m, "The first check said not complete, but Atlas's own facts disagreed; a second check of the files "
                  "themselves found the objective met.")
        return {"complete": True, "verdict": verdict or "The files meet the objective.", "missing": [],
                "requirements": [{"requirement": str(r.get("requirement", ""))[:300], "met": True} for r in reqs][:20]}

    def _facts(self, m: dict[str, Any]) -> list[str]:
        """What Atlas can check itself, without trusting any AI: files the objective names must exist in Atlas's
        folder, and some tool must have done some of the work."""
        problems = []
        root = builtin.workspace()
        for name in dict.fromkeys(NAMED_FILE.findall(m["objective"])):
            hits = [p for p in root.rglob(name) if p.is_file()] if root.is_dir() else []
            if not hits:
                problems.append(f"{name} does not exist in Atlas's folder")
                continue
            body = self._text_of(max(hits, key=lambda p: p.stat().st_mtime))
            if body is not None and not body.strip():
                problems.append(f"{name} is empty")
            elif body and _garbled(body, m["objective"]):
                problems.append(f"{name} looks garbled: its text is not in the alphabet of the request")
            elif body and (want := _lines_wanted(m["objective"])) and len([x for x in body.splitlines() if x.strip()]) < want:
                problems.append(f"{name} has {len([x for x in body.splitlines() if x.strip()])} lines, not the {want} "
                                "the objective asks for")
        final = [st for st in m["steps"] if st["status"] != "replaced"]
        if final and not any(u.get("ok") for st in final for u in st["tools"]):
            problems.append("no tool did any of the work; the steps only claimed it")
        return problems

    @staticmethod
    def _text_of(p: Path) -> str | None:
        """The text of a file, or None when Atlas cannot read it (then it is not judged)."""
        from .productivity import read_document
        from .tools import ToolError

        try:
            if p.suffix.lower() in TEXT_FILES:
                raw = p.read_bytes()[:200_000]
                try:
                    text = raw.decode("utf-8")
                except UnicodeDecodeError:
                    text = raw.decode("cp1252", errors="replace")
                return text.replace("\r\n", "\n")  # Windows line endings, as files_read shows them
            return read_document(p.relative_to(builtin.workspace()).as_posix(), 20_000)
        except (ToolError, OSError, ValueError):
            return None

    def _file_evidence(self, m: dict[str, Any]) -> str:
        """The real contents of the files the mission's tools wrote, so the check rests on facts, not on claims."""
        from .productivity import read_document
        from .tools import ToolError

        ext = {"doc_word": ".docx", "doc_pdf": ".pdf", "doc_sheet": ".xlsx", "doc_slides": ".pptx"}
        found = dict.fromkeys((u["path"], u["tool"]) for s in m["steps"] for u in s["tools"]
                              if u.get("ok") and u.get("path") and u["tool"] in WRITE_TOOLS)
        out = []
        for rel, tool in list(found)[:8]:
            want = ext.get(tool, "")
            if want and not rel.lower().endswith(want):  # the document tools add the extension themselves
                rel += want
            try:
                p = builtin.inside(rel)
                body = None if not p.is_file() else self._text_of(p) if p.suffix.lower() in TEXT_FILES else \
                    read_document(p.relative_to(builtin.workspace()).as_posix(), 600)
            except (ToolError, OSError, ValueError):
                body = None
            out.append(f"- {rel}: " + ("does not exist" if body is None else _exists(rel, body)))
        # the files the objective itself names, wherever they are in Atlas's folder, even if no tool record points there
        root, shown = builtin.workspace(), {r.lower() for r, _ in found} | {r.lower() + ext.get(t, "") for r, t in found}
        for name in list(dict.fromkeys(NAMED_FILE.findall(m["objective"])))[:4]:
            hits = sorted((p for p in root.rglob(name) if p.is_file()), key=lambda p: -p.stat().st_mtime) \
                if root.is_dir() else []
            rel = hits[0].relative_to(root).as_posix() if hits else name
            if rel.lower() in shown:
                continue
            body = self._text_of(hits[0]) if hits else None
            out.append(f"- {rel}: " + ("does not exist" if not hits else _exists(rel, body[:5000]) if body is not None
                                       else "exists, but Atlas cannot read it"))
        return "\n".join(out)

    def _report(self, m: dict[str, Any]) -> None:
        mark = {"done": "✓", "failed": "✗", "pending": "·", "running": "…", "replaced": "↺", "skipped": "–"}
        lines = [f"# Mission: {m['objective']}", "", f"Status: **{m['status']}**  ",
                 f"Started {datetime.fromtimestamp(m['created']):%d %b %Y %H:%M}", ""]
        if m.get("verdict"):
            lines += ["## Verdict", m["verdict"]["verdict"]] + [f"- Missing: {x}" for x in m["verdict"]["missing"]] + [""]
            if m["verdict"].get("requirements"):
                lines += ["## Requirements checked"] + [f"- {'✓' if r['met'] else '✗'} {r['requirement']}"
                                                        for r in m["verdict"]["requirements"]] + [""]
        if m.get("plans_compared"):
            pc = m["plans_compared"]
            lines += ["## Plans compared", f"Two plans were compared and the {'first' if pc['chosen'] == 'A' else 'second'} "
                      f"was chosen{': ' + pc['why'] if pc.get('why') else ''}. The other plan was:"]
            lines += [f"{i}. {t}" for i, t in enumerate(pc["other"], 1)] + [""]
        lines.append("## Steps")
        for s in m["steps"]:
            tools = ", ".join(f"{u['tool']}{'' if u.get('ok') else ' (failed)'}" for u in s["tools"]) or "none"
            lines += [f"{mark.get(s['status'], '?')} **{s['n']}. {s['title']}** ({s['status']}, "
                      f"{s['attempts']} attempt{'s' if s['attempts'] != 1 else ''})",
                      f"   - Result: {s['result'] or '-'}", f"   - Evidence (tools that ran): {tools}"]
        m["report"] = "\n".join(lines)
        name = re.sub(r"[^\w -]", "", m["objective"])[:50].strip() or "mission"
        p = builtin.inside(f"Missions/{datetime.fromtimestamp(m['created']):%Y-%m-%d} {name} {m['id'][:6]}.md")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(m["report"], encoding="utf-8")
        m["report_file"] = p.relative_to(builtin.workspace()).as_posix()
