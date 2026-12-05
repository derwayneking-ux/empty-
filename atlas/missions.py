"""The Mission Director: one objective in, a plan, the work, a check and a report with evidence out.

1. Plan: the strongest brain breaks the objective into 2-8 concrete steps, each with how to tell it is done.
2. Work: each step runs as its own small task with all of Atlas's tools; anything sensitive still asks the user.
3. Check and recover: a step that fails is retried (twice at most) with what went wrong, so a different approach is
   tried; a step that still fails is reported, and the mission stops there rather than pretending.
4. Verify and report: a reviewer reads the objective and every step's result and says whether the mission is really
   complete. The report (steps, results, tools used, verdict) is saved in Atlas's folder under Missions.

Missions are saved after every change, so after a restart an interrupted mission can be resumed from its next step.
Several missions can run at once.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable

from . import builtin
from .config import write_private

PLAN_PROMPT = (
    "You plan missions for a personal assistant that can use tools: web search and reading pages, files and documents "
    "in its own folder (Word, Excel, PowerPoint, PDF), reminders, memory, a calculator, system diagnosis, and "
    "operating Windows apps. Break the objective into concrete steps that build on each other: as few as it really "
    "needs (a simple task is one step, a big objective up to 8). Prefer the most direct tool: to create or change files, "
    "documents or spreadsheets use the file and document tools, not an app with typing; operate apps only when the "
    "objective is about the app itself. Give each "
    "step the specialist best suited to it: researcher (web and reading), writer (documents and files), operator "
    "(apps, windows, keyboard, the computer) or analyst (files, numbers, comparisons). Reply with JSON only, no prose: "
    "{\"steps\": [{\"title\": \"what to do\", \"check\": \"how to tell it is done\", \"role\": \"researcher\"}]}")

ROLES = {"researcher", "writer", "operator", "analyst"}

STEP_PROMPT = (
    "You are carrying out one step of a mission. Use your tools to do the work for real; never claim something was "
    "done unless a tool did it. When finished, end your reply with a line 'RESULT: <what was done, with file names, "
    "numbers or facts>'. If the step cannot be done, end with 'FAILED: <why>'.")

VERIFY_PROMPT = (
    "You verify missions. Read the objective and each step's result and the tools that ran. Reply with JSON only: "
    "{\"complete\": true or false, \"verdict\": \"one or two sentences\", \"missing\": [\"...\"]}. Say complete only if "
    "the results show the objective was achieved; a step that only claims success without a tool doing the work does "
    "not count.")

MAX_RETRIES = 2
MAX_REPLANS = 2  # new plans after a step fails every attempt
WRITE_TOOLS = {"files_write", "doc_word", "doc_pdf", "doc_sheet", "doc_slides", "files_move", "message_draft",
               "calendar_export", "files_restore"}


def _json(text: str) -> Any:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON")
    return json.loads(m.group(0))


class Missions:
    def __init__(self, folder: Path, ask_ai: Callable[[str, str], Awaitable[str]],
                 work: Callable[..., Awaitable[tuple[str, list[dict[str, Any]]]]],
                 audit: Callable[[str, dict], None] = lambda a, d: None, hints: Callable[[], str] = lambda: ""):
        self.hints = hints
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
    def start(self, objective: str, note: str = "") -> dict[str, Any]:
        objective = " ".join(objective.split())[:2000]
        if not objective:
            raise ValueError("What should the mission achieve?")
        m = {"id": uuid.uuid4().hex[:12], "objective": objective, "status": "planning", "steps": [], "log": [],
             "verdict": None, "report": None, "created": time.time(), "updated": time.time()}
        if note:
            self._log(m, note)
        self.save(m)
        self.audit("mission.started", {"id": m["id"], "objective": objective})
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
        for st in m["steps"]:
            if st["status"] in ("running", "failed"):
                st["status"], st["attempts"] = "pending", 0
        m["status"] = "running" if m["steps"] else "planning"
        self._log(m, "Resumed.")
        self.save(m)
        self._launch(mid)
        return m

    def stop(self, mid: str) -> dict[str, Any]:
        t = self.tasks.get(mid)
        if t and not t.done():
            t.cancel()
        m = self.get(mid)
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
        m = self.get(mid)
        try:
            if not m["steps"]:
                await self._plan(m)
            m["status"] = "running"
            self.save(m)
            i = 0
            while i < len(m["steps"]):
                st = m["steps"][i]
                i += 1
                if st["status"] in ("done", "replaced"):
                    continue
                if await self._do_step(m, st):
                    continue
                if m.get("replans", 0) < MAX_REPLANS and await self._replan(m, st):
                    continue  # the new steps come right after the failed one
                m["status"] = "failed"
                self._log(m, f"Step {st['n']} failed after {st['attempts']} attempts; the mission stops here.")
                self._report(m)
                self.save(m)
                return
            m["status"] = "verifying"
            self.save(m)
            await self._verify(m)
            m["status"] = "done" if m["verdict"]["complete"] else "failed"
            self._report(m)
            self.save(m)
            self.audit("mission.finished", {"id": mid, "status": m["status"]})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - the mission records why it stopped
            m["status"] = "failed"
            self._log(m, f"Stopped by an error: {type(exc).__name__}: {exc}")
            self._report(m)
            self.save(m)

    async def _plan(self, m: dict[str, Any]) -> None:
        self._log(m, "Planning.")
        hint = self.hints()
        raw = await self.ask_ai(PLAN_PROMPT, f"Objective: {m['objective']}" + (f"\n\n{hint}" if hint else ""))
        steps = self._parse_steps(raw)
        if not steps:
            steps = [{"title": m["objective"], "check": "The objective is achieved."}]
            self._log(m, "The plan could not be read, so the mission runs as one step.")
        m["steps"] = self._new_steps(steps, 1)
        self._log(m, f"Plan: {len(m['steps'])} steps.")
        self.save(m)

    def _parse_steps(self, raw: str) -> list[dict[str, Any]]:
        try:
            return [s for s in _json(raw).get("steps", []) if isinstance(s, dict) and s.get("title")][:8]
        except (ValueError, AttributeError):
            return []

    def _new_steps(self, steps: list[dict[str, Any]], first: int) -> list[dict[str, Any]]:
        return [{"n": i, "title": str(s["title"])[:300], "check": str(s.get("check", ""))[:300],
                 "role": s.get("role") if s.get("role") in ROLES else "generalist",
                 "status": "pending", "attempts": 0, "result": None, "tools": []}
                for i, s in enumerate(steps, first)]

    async def _replan(self, m: dict[str, Any], failed: dict[str, Any]) -> bool:
        """Adaptive planning: when a step fails every attempt, make a new plan for the rest that avoids what failed."""
        m["replans"] = m.get("replans", 0) + 1
        self._log(m, f"Step {failed['n']} failed; making a new plan for the rest (new plan {m['replans']}).")
        done = "\n".join(f"- {x['title']}: {x['result']}" for x in m["steps"] if x["status"] == "done") or "(nothing yet)"
        tried = "\n".join(f"- {x['title']}: {x['result']}" for x in m["steps"] if x["status"] in ("failed", "replaced"))
        raw = await self.ask_ai(PLAN_PROMPT, f"Objective: {m['objective']}\n\nAlready done:\n{done}\n\nThese steps failed, "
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

    async def _do_step(self, m: dict[str, Any], st: dict[str, Any]) -> bool:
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
            if (res and not fail) or unmarked:
                st["status"], st["result"] = "done", (res.group(1) if res else answer).strip()[:2000]
                self._log(m, f"Step {st['n']} done.")
                self.save(m)
                return True
            problem = (fail.group(1).strip() if fail else "The step did not report a result.")[:500]
            if failed_tools:
                problem += f" (tools that failed or were not allowed: {', '.join(failed_tools)})"
            st["result"] = problem
            self._log(m, f"Step {st['n']} attempt {st['attempts']} failed: {problem}")
        st["status"] = "failed"
        self.save(m)
        return False

    async def _verify(self, m: dict[str, Any]) -> None:
        self._log(m, "Verifying the result.")

        def describe(s: dict[str, Any]) -> str:
            return (f"Step {s['n']}: {s['title']}\nResult: {s['result']}\nTools: "
                    + (", ".join(f"{u['tool']}{'' if u.get('ok') else ' (failed)'}" for u in s["tools"]) or "none"))

        final = [describe(s) for s in m["steps"] if s["status"] != "replaced"]
        earlier = [describe(s) for s in m["steps"] if s["status"] == "replaced"]
        text = f"Objective: {m['objective']}\n\nThe work:\n\n" + "\n\n".join(final)
        if earlier:
            text += ("\n\nEarlier attempts that failed and were replaced by a new plan (judge the work above, not "
                     "these):\n\n" + "\n\n".join(earlier))
        evidence = self._file_evidence(m)
        if evidence:
            text += ("\n\nEvidence checked by Atlas itself, not claimed by any step: the files the tools wrote, as they "
                     "are now:\n\n" + evidence)
        raw = await self.ask_ai(VERIFY_PROMPT, text)
        try:
            v = _json(raw)
            m["verdict"] = {"complete": bool(v.get("complete")), "verdict": str(v.get("verdict", ""))[:1000],
                            "missing": [str(x)[:300] for x in v.get("missing", [])][:10]}
        except (ValueError, AttributeError):
            m["verdict"] = {"complete": False, "verdict": "The check could not be read, so completion is not confirmed.",
                            "missing": []}
        facts = self._facts(m)
        if facts and m["verdict"]["complete"]:  # Atlas's own check of the facts overrides what the AI concluded
            m["verdict"] = {"complete": False, "missing": facts[:10],
                            "verdict": "Atlas's own check found the work is not finished: " + "; ".join(facts[:3]) + "."}
        self._log(m, ("Verified complete: " if m["verdict"]["complete"] else "Not complete: ") + m["verdict"]["verdict"])

    def _facts(self, m: dict[str, Any]) -> list[str]:
        """What Atlas can check itself, without trusting any AI: files the objective names must exist in Atlas's
        folder, and some tool must have done some of the work."""
        problems = []
        root = builtin.workspace()
        for name in dict.fromkeys(re.findall(r"\b[\w-]+\.(?:txt|md|csv|json|docx|xlsx|pptx|pdf|ics|html)\b",
                                             m["objective"], re.I)):
            hits = [p for p in root.rglob(name) if p.is_file()] if root.is_dir() else []
            if not hits:
                problems.append(f"{name} does not exist in Atlas's folder")
        final = [st for st in m["steps"] if st["status"] != "replaced"]
        if final and not any(u.get("ok") for st in final for u in st["tools"]):
            problems.append("no tool did any of the work; the steps only claimed it")
        return problems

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
                body = read_document(p.relative_to(builtin.workspace()).as_posix(), 600) if p.is_file() else None
            except (ToolError, OSError, ValueError):
                body = None
            out.append(f"- {rel}: " + ("does not exist" if body is None else f"exists, it contains:\n{body.strip()}"))
        return "\n".join(out)

    def _report(self, m: dict[str, Any]) -> None:
        mark = {"done": "✓", "failed": "✗", "pending": "·", "running": "…", "replaced": "↺"}
        lines = [f"# Mission: {m['objective']}", "", f"Status: **{m['status']}**  ",
                 f"Started {datetime.fromtimestamp(m['created']):%d %b %Y %H:%M}", ""]
        if m.get("verdict"):
            lines += ["## Verdict", m["verdict"]["verdict"]] + [f"- Missing: {x}" for x in m["verdict"]["missing"]] + [""]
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
