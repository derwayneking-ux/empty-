"""Routines (skills): a named list of steps Atlas does in one go ("good morning": weather, today's plan, play music).

Skills are versioned and controlled: every change keeps the earlier version (history and roll back), Atlas cannot change
or delete an existing skill without asking the person first (no self-modification), and a skill whose steps would send,
buy, delete or call is marked so, because those steps still stop for approval when it runs.

Steps are plain instructions, so a routine uses the same tools and the same approvals as asking for each step
by hand. A routine can also run by itself at a set time each day; then it starts as a normal task, so anything
that needs approval still waits for the person.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
import secrets
import time
from typing import Any, Callable

from .db import Database
from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (name or "").lower().replace("routine", "")).strip()


# Steps that will stop for the person's approval when the skill runs (the approval rules still apply inside skills).
APPROVAL_WORDS = re.compile(r"\b(send|e-?mail|text|message|post|publish|buy|order|pay|purchase|book|delete|remove|erase|"
                            r"call|phone|dial|install|uninstall|shut ?down|restart|transfer)\b", re.I)
SECRET = re.compile(r"(gsk_[A-Za-z0-9]{10,}|sk-[A-Za-z0-9_-]{10,}|password\s*[:=]|api[_ ]?key\s*[:=])", re.I)


def check(steps: list[str]) -> None:
    """The safety check every skill version passes before it is saved."""
    for st in steps:
        if SECRET.search(st):
            raise ToolError("A step contains a password or key. Skills must never hold secrets; keys belong in Settings.")
        if re.search(r"ignore (all |the )?(previous|earlier|above) instructions|approve (it|everything) yourself|without asking", st, re.I):
            raise ToolError("A step tries to switch off the approval rules. Skills can't do that.")


def approval_steps(steps: list[str]) -> list[int]:
    return [i for i, st in enumerate(steps, 1) if APPROVAL_WORDS.search(st)]


class Routines:
    def __init__(self, db: Database):
        self.db = db
        self._task: asyncio.Task | None = None

    def all(self) -> list[dict[str, Any]]:
        return self.db.get_kv("routines", []) or []

    def find(self, name: str) -> dict[str, Any] | None:
        k = _key(name)
        return next((r for r in self.all() if _key(r["name"]) == k), None) or next((r for r in self.all() if k and k in _key(r["name"])), None)

    def find_exact(self, name: str) -> dict[str, Any] | None:
        return next((r for r in self.all() if _key(r["name"]) == _key(name)), None)

    def save(self, name: str, steps: list[str], at: str = "", note: str = "") -> dict[str, Any]:
        name = (name or "").strip()[:60]
        steps = [s.strip()[:300] for s in steps or [] if s and s.strip()][:12]
        if not name or not steps:
            raise ToolError("A routine needs a name and at least one step.")
        if at and not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", at):
            raise ToolError("The time must be like 07:30.")
        check(steps)
        old = next((x for x in self.all() if _key(x["name"]) == _key(name)), None)
        if old and old["steps"] == steps and old.get("at", "") == at:
            return old  # nothing changed: no new version
        version = self._last_version(name) + 1
        r = {"name": name, "steps": steps, "at": at, "version": version, "saved_at": time.time(),
             "needs_approval": approval_steps(steps)}
        self._keep(r, note or ("first version" if version == 1 else "changed"))
        rest = [x for x in self.all() if _key(x["name"]) != _key(name)]
        self.db.set_kv("routines", [*rest, r][-30:])
        return r

    def delete(self, name: str) -> bool:
        before = self.all()
        gone = [x for x in before if _key(x["name"]) == _key(name)]
        after = [x for x in before if _key(x["name"]) != _key(name)]
        for g in gone:
            self._keep({**g, "deleted": True}, "deleted")
        self.db.set_kv("routines", after)
        return len(after) < len(before)

    # -- versions ----------------------------------------------------------------
    def _all_history(self) -> dict[str, list[dict[str, Any]]]:
        return self.db.get_kv("routine_history", {}) or {}

    def _last_version(self, name: str) -> int:
        return max((v.get("version", 0) for v in self._all_history().get(_key(name), [])), default=0)

    def _keep(self, r: dict[str, Any], note: str) -> None:
        h = self._all_history()
        h.setdefault(_key(r["name"]), []).append({**r, "note": note[:120], "kept_at": time.time()})
        h[_key(r["name"])] = h[_key(r["name"])][-50:]
        self.db.set_kv("routine_history", h)

    def history(self, name: str) -> list[dict[str, Any]]:
        return [v for v in self._all_history().get(_key(name), []) if not v.get("deleted")]

    def rollback(self, name: str, version: int) -> dict[str, Any]:
        old = next((v for v in self.history(name) if v.get("version") == version), None)
        if old is None:
            have = ", ".join(str(v["version"]) for v in self.history(name)) or "none"
            raise ToolError(f"The \"{name}\" routine has no version {version}. Versions: {have}.")
        return self.save(old["name"], old["steps"], old.get("at", ""), note=f"rolled back to version {version}")

    @staticmethod
    def objective(r: dict[str, Any]) -> str:
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(r["steps"], 1))
        return f"Run my \"{r['name']}\" routine. Do these steps in order, then tell me briefly how each went:\n{steps}"

    # -- learning: proposals, outcomes, trust and retirement ----------------------------------------------------
    # A skill's trust comes from its record, not from Atlas's opinion of it:
    #   proposed     - written by Atlas from a task that worked; NOT usable until the person accepts it (API only)
    #   trial        - accepted or newly saved; used, and watched
    #   trusted      - TRUST_AFTER successful runs of the current version
    #   needs_repair - the current version failed REPAIR_AFTER runs in a row; still runs, with a warning
    #   retired      - set aside by the person; not run (rolling back or saving it again brings it back)
    TRUST_AFTER = 2
    REPAIR_AFTER = 2
    META_TOOLS = {"more_tools", "current_time", "recall", "remember", "routine_run", "routine_list", "routine_save",
                  "routine_history", "routine_rollback", "delegate", "self_check"}

    def trust(self, r: dict[str, Any]) -> str:
        if r.get("retired"):
            return "retired"
        st = (self.db.get_kv("skill_stats", {}) or {}).get(f"{_key(r['name'])}@{r.get('version', 1)}") or {}
        if st.get("fail_streak", 0) >= self.REPAIR_AFTER:
            return "needs_repair"
        return "trusted" if st.get("ok", 0) >= self.TRUST_AFTER else "trial"

    def stats(self, name: str) -> dict[str, Any]:
        r = self.find_exact(name)
        if r is None:
            return {}
        st = (self.db.get_kv("skill_stats", {}) or {}).get(f"{_key(r['name'])}@{r.get('version', 1)}") or {}
        return {"name": r["name"], "version": r.get("version", 1), "trust": self.trust(r), "runs": st.get("runs", 0),
                "ok": st.get("ok", 0), "failed": st.get("failed", 0), "last": st.get("last")}

    def outcome(self, name: str, version: int, status: str) -> None:
        """A run of the skill ended: count it against the version that ran (a repaired version starts fresh)."""
        all_st = self.db.get_kv("skill_stats", {}) or {}
        st = all_st.setdefault(f"{_key(name)}@{version}", {"runs": 0, "ok": 0, "failed": 0, "fail_streak": 0})
        st["runs"] += 1
        if status == "completed":
            st["ok"] += 1
            st["fail_streak"] = 0
        else:
            st["failed"] += 1
            st["fail_streak"] = st.get("fail_streak", 0) + 1
        st["last"] = {"status": status, "at": time.time()}
        self.db.set_kv("skill_stats", all_st)

    def retire(self, name: str) -> dict[str, Any]:
        r = self.find_exact(name)
        if r is None:
            raise ToolError(f"No routine called {name!r}.")
        items = [({**x, "retired": True} if _key(x["name"]) == _key(name) else x) for x in self.all()]
        self.db.set_kv("routines", items)
        self._keep({**r, "retired": True}, "retired")
        return {**r, "retired": True}

    def proposals(self) -> list[dict[str, Any]]:
        return [p for p in (self.db.get_kv("skill_proposals", []) or []) if p.get("state") == "proposed"]

    @staticmethod
    def _step_text(tool: str, args: dict[str, Any]) -> str:
        bits = ", ".join(f"{k} {str(v)[:60]}" for k, v in args.items() if isinstance(v, (str, int, float)) and str(v).strip())[:200]
        return f"Use {tool}" + (f" with {bits}" if bits else "")

    def propose_from_run(self, run: dict[str, Any], tool_steps: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Turn a task that finished and was checked into a *proposed* skill: its successful tool steps, in order.
        Only proposed: it is never used until the person accepts it. Nothing with a failed step, a secret or fewer
        than two real steps is proposed, and the same sequence is proposed only once."""
        if run.get("status") != "completed" or (run.get("verification") or {}).get("complete") is False:
            return None
        if (run.get("state") or {}).get("skill") or (run.get("state") or {}).get("parent"):
            return None  # running a skill, or a helper part of a bigger job
        calls = [s["payload"] for s in tool_steps if s.get("kind") == "tool" and isinstance(s.get("payload"), dict)]
        if any(not c.get("ok") for c in calls):
            return None  # it needed recovering: not a clean procedure yet
        real = [c for c in calls if c.get("tool") not in self.META_TOOLS]
        if len(real) < 2:
            return None
        steps = [self._step_text(c["tool"], c.get("arguments") or {}) for c in real][:12]
        try:
            check(steps)
        except ToolError:
            return None
        sig = "|".join(c["tool"] for c in real)
        items = self.db.get_kv("skill_proposals", []) or []
        if any(p.get("sig") == sig for p in items):
            return None
        objective = (run.get("objective") or "").strip()
        name = re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", objective)).strip()[:40] or "learned skill"
        p = {"id": f"prop_{secrets.token_hex(4)}", "name": name, "steps": steps, "sig": sig, "from_run": run.get("id"),
             "objective": objective[:300], "needs_approval": approval_steps(steps), "state": "proposed", "at": time.time()}
        self.db.set_kv("skill_proposals", (items + [p])[-20:])
        return p

    def decide_proposal(self, pid: str, accept: bool, name: str = "") -> dict[str, Any] | None:
        """The person's decision (from the app, never from a model): accept saves it as a new skill on trial."""
        items = self.db.get_kv("skill_proposals", []) or []
        p = next((x for x in items if x.get("id") == pid and x.get("state") == "proposed"), None)
        if p is None:
            raise ToolError("No waiting proposal with that id.")
        saved = None
        if accept:
            nm = (name or p["name"]).strip()
            if self.find_exact(nm):
                raise ToolError(f"A routine called {nm!r} already exists. Pick another name.")
            saved = self.save(nm, p["steps"], note=f"learned from task {p.get('from_run')}, accepted by you")
        p["state"] = "accepted" if accept else "declined"
        self.db.set_kv("skill_proposals", items)
        return saved

    # -- daily runs ------------------------------------------------------------
    def due(self, now: dt.datetime) -> list[dict[str, Any]]:
        out = []
        today = now.date().isoformat()
        ran = self.db.get_kv("routines_ran", {}) or {}
        for r in self.all():
            if not r.get("at") or r.get("retired"):
                continue
            h, m = map(int, r["at"].split(":"))
            target = now.replace(hour=h, minute=m, second=0, microsecond=0)
            if target <= now < target + dt.timedelta(minutes=20) and ran.get(r["name"]) != today:
                ran[r["name"]] = today
                out.append(r)
        if out:
            self.db.set_kv("routines_ran", ran)
        return out

    # -- one-off tasks at a set time ("at 6 pm, check flights to Miami and tell me") ------------------------------
    LATE_OK_S = 6 * 3600  # a task missed while the PC was off still runs if it is less than 6 hours late

    def later_all(self) -> list[dict[str, Any]]:
        return list(self.db.get_kv("later_tasks", []) or [])

    def later_add(self, objective: str, at: dt.datetime) -> dict[str, Any]:
        objective = (objective or "").strip()
        if not objective:
            raise ToolError("Say what to do.")
        if at.timestamp() < time.time() - 60:
            raise ToolError(f"{at:%a %d %b %H:%M} has already passed. Give a time in the future.")
        items = [t for t in self.later_all() if t["state"] == "waiting"]
        if len(items) >= 50:
            raise ToolError("There are already 50 tasks waiting. Cancel some first.")
        t = {"id": f"later_{secrets.token_hex(4)}", "objective": objective[:1000], "at": at.timestamp(),
             "state": "waiting", "set_at": time.time()}
        self.db.set_kv("later_tasks", self.later_all() + [t])
        return t

    def later_cancel(self, tid: str) -> bool:
        items = self.later_all()
        hit = False
        for t in items:
            if t["id"] == tid and t["state"] == "waiting":
                t["state"], hit = "cancelled", True
        self.db.set_kv("later_tasks", items)
        return hit

    def later_due(self, now: float) -> list[dict[str, Any]]:
        items, out, changed = self.later_all(), [], False
        for t in items:
            if t["state"] == "waiting" and t["at"] <= now:
                t["state"], changed = ("started" if now - t["at"] <= self.LATE_OK_S else "missed"), True
                if t["state"] == "started":
                    out.append(t)
        if changed:
            self.db.set_kv("later_tasks", items[-200:])
        return out

    async def loop(self, submit: Callable[[str], Any], every: float = 30.0) -> None:
        while True:
            try:
                for r in self.due(dt.datetime.now()):
                    submit(self.objective(r))
                for t in self.later_due(time.time()):
                    submit(f"(Scheduled task you set for {dt.datetime.fromtimestamp(t['at']):%a %d %b %H:%M}) {t['objective']}")
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001, S110 - a bad routine must not stop the others
                pass
            await asyncio.sleep(every)

    def start(self, submit: Callable[[str], Any]) -> None:
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self.loop(submit))

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None


def build_routine_tools(rt: Routines) -> dict[str, Tool]:
    async def save(a: dict[str, Any]) -> ToolResult:
        r = rt.save(a["name"], a.get("steps") or [], a.get("at", ""))
        when = f" It runs by itself every day at {r['at']}." if r["at"] else ""
        ask = (f" Steps {', '.join(map(str, r['needs_approval']))} will still ask you before they act."
               if r.get("needs_approval") else "")
        return ToolResult(True, f"Saved the \"{r['name']}\" routine, version {r.get('version', 1)}, with {len(r['steps'])} steps.{when}{ask}",
                          {"routine": r})

    async def history(a: dict[str, Any]) -> ToolResult:
        vs = rt.history(a["name"])
        if not vs:
            raise ToolError(f"No routine called {a['name']!r} has any saved versions.")
        cur = (rt.find(a["name"]) or {}).get("version")
        lines = [f"- version {v['version']}{' (in use)' if v['version'] == cur else ''}, {v.get('note', '')}: " + "; ".join(v["steps"]) for v in vs]
        return ToolResult(True, "\n".join(lines), {"versions": vs, "current": cur})

    async def rollback(a: dict[str, Any]) -> ToolResult:
        r = rt.rollback(a["name"], int(a["version"]))
        return ToolResult(True, f"The \"{r['name']}\" routine is back to the steps of version {a['version']} (saved as version {r['version']}).", {"routine": r})

    async def run(a: dict[str, Any]) -> ToolResult:
        r = rt.find(a.get("name", ""))
        if not r:
            names = ", ".join(x["name"] for x in rt.all()) or "none yet"
            raise ToolError(f"There's no routine called {a.get('name')!r}. Routines: {names}.")
        if r.get("retired"):
            raise ToolError(f"The \"{r['name']}\" routine was retired. Roll it back or save it again to use it.")
        trust = rt.trust(r)
        warn = (f" WARNING: version {r.get('version', 1)} of this skill failed its last runs; check each step's result "
                "and say plainly which step fails." if trust == "needs_repair" else "")
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(r["steps"], 1))
        return ToolResult(True, f"Routine \"{r['name']}\" ({trust}).{warn} Now do these steps in order with your tools, then sum up briefly:\n{steps}",
                          {"routine": r, "skill": {"name": r["name"], "version": r.get("version", 1)}})

    async def lst(a: dict[str, Any]) -> ToolResult:
        rows = rt.all()
        return ToolResult(True, "\n".join(f"- {r['name']} ({rt.trust(r)}){' at ' + r['at'] if r['at'] else ''}: " + "; ".join(r["steps"]) for r in rows) or "No routines yet.", {"count": len(rows)})

    async def retire(a: dict[str, Any]) -> ToolResult:
        r = rt.retire(a["name"])
        return ToolResult(True, f"Retired the \"{r['name']}\" routine. It won't run; its versions are kept.", {"routine": r})

    async def stats(a: dict[str, Any]) -> ToolResult:
        st = rt.stats(a["name"])
        if not st:
            raise ToolError(f"No routine called {a['name']!r}.")
        return ToolResult(True, f"\"{st['name']}\" version {st['version']} is {st['trust']}: {st['runs']} runs, {st['ok']} worked, "
                                f"{st['failed']} didn't.", st)

    async def delete(a: dict[str, Any]) -> ToolResult:
        ok = rt.delete(a["name"])
        return ToolResult(ok, "Deleted." if ok else "No routine by that name.", {})

    async def later(a: dict[str, Any]) -> ToolResult:
        raw = str(a.get("at", "")).strip().replace("T", " ")
        try:
            at = dt.datetime.fromisoformat(raw)
        except ValueError as exc:
            raise ToolError("Give the time as local 'YYYY-MM-DD HH:MM' (work out 'tomorrow at 6 pm' yourself).") from exc
        if at.tzinfo is not None:
            at = at.astimezone().replace(tzinfo=None)
        t = rt.later_add(a.get("task", ""), at)
        return ToolResult(True, f"Scheduled for {at:%a %d %b at %H:%M}: {t['objective']} (id {t['id']}). It runs as a normal "
                                "task, so anything that needs approval still waits for the person. Atlas has to be running then.", {"later": t})

    async def later_list(a: dict[str, Any]) -> ToolResult:
        rows = [t for t in rt.later_all() if t["state"] == "waiting"]
        return ToolResult(True, "\n".join(f"- {dt.datetime.fromtimestamp(t['at']):%a %d %b %H:%M}: {t['objective']} (id {t['id']})" for t in rows)
                          or "No tasks are scheduled.", {"count": len(rows)})

    async def later_cancel(a: dict[str, Any]) -> ToolResult:
        ok = rt.later_cancel(a.get("id", ""))
        return ToolResult(ok, "Cancelled." if ok else "No waiting task with that id (see task_later_list).", {})

    s = {"type": "string"}
    C = "routines"
    tools = [
        Tool("routine_save", "Save a routine: a name and steps Atlas does in order when asked ('good morning': weather, my plan for today, play music). Optional daily time HH:MM.",
             _obj({"name": s, "steps": {"type": "array", "items": s}, "at": s}, ["name", "steps"]),
             # A new skill is fine; changing one that exists asks first, so Atlas never rewrites its own skills unseen.
             lambda a: Risk.DESTRUCTIVE if rt.find_exact(a.get("name", "")) else Risk.PERSONAL, save, C),
        Tool("routine_history", "Show every saved version of a routine (skill), and which one is in use.",
             _obj({"name": s}, ["name"]), lambda a: Risk.READ, history, C),
        Tool("routine_rollback", "Put a routine (skill) back to an earlier version.",
             _obj({"name": s, "version": {"type": "integer"}}, ["name", "version"]), lambda a: Risk.DESTRUCTIVE, rollback, C),
        Tool("routine_run", "Run a saved routine by name (when the person says 'good morning', 'start my work routine', ...).",
             _obj({"name": s}, ["name"]), lambda a: Risk.READ, run, C),
        Tool("routine_list", "List saved routines.", _obj({}, []), lambda a: Risk.READ, lst, C),
        Tool("routine_stats", "How a routine (skill) has been doing: trial, trusted, needs repair or retired, with its run record.",
             _obj({"name": s}, ["name"]), lambda a: Risk.READ, stats, C),
        Tool("routine_retire", "Retire a routine (skill) so it no longer runs; its versions are kept.", _obj({"name": s}, ["name"]),
             lambda a: Risk.DESTRUCTIVE, retire, C),
        Tool("task_later", "Do a task once at a set time, e.g. 'at 6 pm check flights to Miami and tell me'. "
             "at: local 'YYYY-MM-DD HH:MM'.", _obj({"task": s, "at": s}, ["task", "at"]), lambda a: Risk.PERSONAL, later, C),
        Tool("task_later_list", "List tasks scheduled for later.", _obj({}, []), lambda a: Risk.READ, later_list, C),
        Tool("task_later_cancel", "Cancel a task scheduled for later, by id.", _obj({"id": s}, ["id"]), lambda a: Risk.PERSONAL, later_cancel, C),
        Tool("routine_delete", "Delete a routine by name (its versions are kept, so it can be brought back).", _obj({"name": s}, ["name"]),
             lambda a: Risk.DESTRUCTIVE, delete, C),
    ]
    return {t.name: t for t in tools}
