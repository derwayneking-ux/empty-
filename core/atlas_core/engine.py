"""Durable run engine: plan -> act (tools, approvals) -> verify -> answer.

Every step is checkpointed to SQLite (runs.state holds the full model transcript and the
phase), so a run survives restarts and can be paused, resumed or cancelled. Every tool call
passes through the permission policy no matter what the model asks for.
"""

from __future__ import annotations

import asyncio
import sqlite3
import inspect
import json
import re
import time
from pathlib import Path
from typing import Any

from .config import Settings
from .db import Database
from .modes import PROFILES, Mode, route
from .persona import PLANNER, VERIFIER, core_prompt
from .privacy import PRIVACY_KEY, privacy_on
from .providers import ModelRouter, ProviderError
from .providers.base import Message, ToolCall
from .security import AuditLog, Autonomy, Decision, EmergencyStop, Risk, decide
from .browser import BrowserManager
from .computer import ComputerController, ComputerError
from .providers import NoProviderConfigured
from .tools import Tool, ToolError, ToolResult, build_tools
from .tools.browser import build_browser_tools
from .tools.travel import FlightSearch, build_travel_tools
from .tools.computer import build_computer_tools, png_data_url
from .contacts import Contacts, build_contact_tools
from .clipboard import ClipboardHistory, build_clipboard_tools
from .routines import Routines, build_routine_tools
from .tools.everyday import Focus, Timers, build_everyday_tools, press_media
from .tools.finance import build_finance_tools
from .tools.music import Player, build_music_tools
from .tools.reading import Reader, build_reading_tools
from .catchup import CatchUp, build_catchup_tools
from .tools.personal import Personal, build_personal_tools
from .situation import classify
from .tools.handy import Handy, build_handy_tools
from .tools.life import Life, build_life_tools
from .tools.insight import build_insight_tools
from .watchtower import Watchtower, build_watch_tools
from .skills import SkillLibrary, build_skill_tools
from .talkstyle import build_talkstyle_tools
from .mcp import McpRegistry, build_mcp_tools
from .gamedev import build_gamedev_tools, build_unreal_tools
from .toolpick import CORE, GROUPS, groups_for, more_tools_tool, select
from . import agents as agentlib
from . import recovery

ACTIVE = ("queued", "planning", "running", "verifying")
TERMINAL = ("completed", "incomplete", "failed", "cancelled", "stopped")


# A reply that gives up without trying ("I can't check live prices", "I don't have real-time access") while tools
# that could do it were on offer. Atlas then gets one nudge to actually try, instead of the refusal being the answer.
_REFUSAL = re.compile(r"\bI\s*(?:can(?:no|['\u2019])t|cannot|am\s+(?:not\s+able|unable)|['\u2019]m\s+(?:not\s+able|unable))\b|"
                      r"\bI\s+do(?:n['\u2019]t|\s+not)\s+have\s+(?:the\s+ability|access|real[- ]time|live|current|up[- ]to[- ]date|a\s+way)|"
                      r"\bas an ai\b|\bmy (?:knowledge|training) (?:cutoff|cut-off|data)", re.I)
_TRANSIENT = ("rate_minute", "quota_day", "outage", "network", "too_large")
_URL = re.compile(r"https?://[^\s\]\)\"'<>]+")

_CLAIMS_ACTION = re.compile(r"\bI(?:'ve| have)?\s+(?:just\s+)?(?:created|saved|sent|deleted|removed|opened|wrote|written|moved|installed|ran|run|booked|scheduled|called|emailed|downloaded|uploaded|updated|changed|fixed)\b", re.I)


class _SentenceStream:
    """Collects streamed text and passes it on one sentence at a time (what text-to-speech wants)."""

    _END = re.compile(r"[.!?…:;](?:[\"')\]]*)\s+|\n+")

    def __init__(self, emit: Any):
        self.emit = emit
        self.buf = ""
        self.sent = False

    def feed(self, text: str) -> None:
        self.buf += text
        last = None
        for m in self._END.finditer(self.buf):
            last = m
        if last is not None and last.end() >= 20:
            out, self.buf = self.buf[: last.end()], self.buf[last.end():]
            if out.strip():
                self.sent = True
                self.emit(out.strip())

    def flush(self) -> None:
        if self.buf.strip():
            self.emit(self.buf.strip())
        self.buf = ""

    def drop(self) -> None:
        if self.sent:
            self.emit("")  # tells the app to discard what it queued for this run
        self.buf = ""
        self.sent = False


class EngineError(Exception):
    pass


def extract_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else None
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            v = json.loads(m.group(0))
            return v if isinstance(v, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _browser_search(bm: BrowserManager):
    """Search with Atlas's own browser, for when every search page refuses plain requests."""
    async def run(q: str) -> list[dict[str, str]]:
        tab = (await bm.search(q, "bing", session="spider"))["tab"]
        try:
            links = (await bm.read(tab, "links", max_chars=20000))["content"]
        finally:
            await bm.close_tab(tab)
        out = []
        for line in links.splitlines():
            m = re.match(r"- (.*?): (https?://\S+)$", line)
            if m and len(m.group(1)) > 15 and not re.search(r"bing\.com|microsoft\.com|msn\.com", m.group(2)):
                out.append({"url": m.group(2), "title": m.group(1), "snippet": ""})
        return out[:8]
    return run


class Engine:
    def __init__(self, settings: Settings, db: Database, audit: AuditLog, router: ModelRouter, tools: dict[str, Tool] | None = None,
                 computer: ComputerController | None = None, browser: BrowserManager | None = None):
        self.s = settings
        self.db = db
        self.audit = audit
        self.router = router
        self.estop = EmergencyStop(db)
        self.computer = computer
        self.browser = browser
        self.personal = Personal(db, settings)
        from .meaning import Meaning

        # meaning-based memory search (vectors when a free embedding brain is set up, else related words from Groq)
        self.personal.meaning = Meaning(db, settings, router if getattr(router, "override", None) is None else None)  # type: ignore[attr-defined]
        self.timers = Timers(self.personal)
        self.focus = Focus(self.personal)
        self.contacts = Contacts(db, settings)
        self.routines = Routines(db)
        self.life = Life(db, [f.strip() for f in (getattr(settings, "news_feeds", "") or "").split(",") if f.strip()] or None)
        self.watchtower = Watchtower(db, Reader(), None, notify=self.personal.push_notice)
        # combined in from other projects: skill packs, talk styles, MCP servers, game-dev helpers, Unreal bridges
        self.skills = SkillLibrary(user_dir=Path(settings.data_dir) / "skills")
        self.mcp = McpRegistry(Path(settings.data_dir) / "mcp_servers.json")
        if tools is None:
            tools = build_tools(settings)
            tools.update(build_skill_tools(self.skills))
            tools.update(build_talkstyle_tools(settings))
            tools.update(build_mcp_tools(self.mcp))
            tools.update(build_gamedev_tools(Path(settings.data_dir)))
            tools.update(build_unreal_tools(settings))
            tools.update(build_personal_tools(self.personal))
            tools.update(build_everyday_tools(self.timers, settings, self.focus))
            tools.update(build_contact_tools(self.contacts))
            tools.update(build_routine_tools(self.routines))
            tools.update(build_reading_tools())
            from .tools.audio import build_audio_tools

            tools.update(build_audio_tools(settings, router))
            from .council import build_council_tools

            tools.update(build_council_tools(router))
            tools.update(build_finance_tools())
            tools.update(build_life_tools(self.life))
            tools.update(build_handy_tools(Handy()))
            from .tools.pcpower import build_pcpower_tools

            tools.update(build_pcpower_tools())
            tools.update(build_insight_tools(settings))
            tools.update(build_catchup_tools(CatchUp(db, self.personal, self.life)))
            tools.update(build_music_tools(Player(press_play=lambda: press_media("play_pause"))))
            if computer is None and settings.computer_control:
                self.computer = computer = ComputerController(settings)
            if computer is not None:
                vision = self._vision if self._vision_available() else None
                tools.update(build_computer_tools(computer, settings, vision))
            if browser is None and settings.browser_automation:
                self.browser = browser = BrowserManager(settings)
            from .spider import Spider, build_spider_tools

            tools.update(build_spider_tools(Spider(browser_search=_browser_search(browser) if browser is not None else None)))
            if browser is not None:
                tools.update(build_browser_tools(browser, settings))
                tools.update(build_travel_tools(browser))
                self.watchtower.flights = FlightSearch(browser)
            tools.update(build_watch_tools(self.watchtower))
        self.clipboard = ClipboardHistory(db, computer.clipboard_get if computer is not None else None, settings.clipboard_history)
        if "fs_list" in tools and "clipboard_history" not in tools:
            tools.update(build_clipboard_tools(self.clipboard, computer.clipboard_set if computer is not None else None))
        if "fs_list" in tools and "privacy_mode" not in tools:
            tools["privacy_mode"] = self._privacy_tool()
        if "fs_list" in tools and "vault_search" not in tools:
            from .tools import PathGuard
            from .vault import Vault, build_vault_tools

            self.vault = Vault(Path(settings.data_dir) / "vault.db", PathGuard(settings))
            tools.update(build_vault_tools(self.vault))
        if "fs_list" in tools and "self_check" not in tools:
            tools.update(self._diagnostic_tools())
        if "fs_list" in tools and "delegate" not in tools:
            tools.update(agentlib.build_agent_tools(self._submit_part, self.wait, self.db.get_run))
        if "more_tools" not in tools:
            tools["more_tools"] = more_tools_tool({t.category for t in tools.values()} - {agentlib.GROUP})
        self.tools = tools
        self.router.local_only = privacy_on(db)
        self._tasks: dict[str, asyncio.Task] = {}
        self._control: dict[str, str] = {}
        self._steer: dict[str, list[str]] = {}  # things the user said while a task runs, read before its next step
        self._told_wait: set[str] = set()  # runs already told out loud that a brain is busy
        self._subscribers: set[asyncio.Queue] = set()

    # ------------------------------------------------------------------ Privacy Mode
    def privacy_status(self) -> dict[str, Any]:
        on = privacy_on(self.db)
        local = [n for n, c in self.s.providers.items() if c.local and c.configured]
        return {"on": on, "local_brain": bool(local),
                "paused": ["new memories", "clipboard history", "watches", "online brains", "speech to text"] if on else [],
                "note": ("" if not on or local else
                         "No brain on this computer is set up, so Atlas can't answer until Privacy Mode is off or Ollama is set up.")}

    def set_privacy(self, on: bool) -> dict[str, Any]:
        """One switch: no new memories or clipboard entries, no watch checks, and only brains on this computer."""
        self.db.set_kv(PRIVACY_KEY, bool(on))
        self.router.local_only = bool(on)
        self.audit.record("user", "privacy.mode", {"on": bool(on)})
        return self.privacy_status()

    def _privacy_tool(self) -> Tool:
        async def run(a: dict[str, Any]) -> ToolResult:
            if a.get("on") is None:
                st = self.privacy_status()
            else:
                st = self.set_privacy(bool(a["on"]))
            if st["on"]:
                text = ("Privacy Mode is ON: no new memories, no clipboard history, no watch checks, and nothing is sent to "
                        "online brains or speech-to-text. " + st["note"])
            else:
                text = "Privacy Mode is OFF: Atlas works normally."
            return ToolResult(True, text.strip(), st)

        return Tool("privacy_mode", "Turn Privacy Mode on or off (on=true/false), or omit 'on' to see whether it is on. When on, "
                    "Atlas saves no new memories or clipboard entries, pauses watches, and uses only a brain on this computer.",
                    {"type": "object", "properties": {"on": {"type": "boolean"}}, "required": []},
                    lambda a: Risk.WRITE if a.get("on") is False else Risk.READ, run, "files")

    def _diagnostic_tools(self) -> dict[str, Tool]:
        from . import diagnostics

        async def self_check(a: dict[str, Any]) -> ToolResult:
            report = await diagnostics.run_all(self, network=bool(a.get("network")))
            return ToolResult(True, diagnostics.describe(report), report)

        async def export(a: dict[str, Any]) -> ToolResult:
            report = await diagnostics.run_all(self, network=False)
            text = diagnostics.export_text(report, Path(self.s.data_dir) / "atlas.log", self.audit.redact)
            dest = Path(self.s.workspace) / f"Atlas diagnostics {time.strftime('%Y-%m-%d %H%M')}.txt"
            dest.write_text(text, encoding="utf-8")
            return ToolResult(dest.exists(), f"Wrote {dest} ({len(text):,} characters). Keys, card numbers, emails and phone "
                              "numbers were removed. Nothing was sent anywhere; the user decides who to give it to.", {"path": str(dest)})

        return {
            "self_check": Tool("self_check", "Check Atlas itself: brains and why any are resting, the local brain, disk space, the "
                               "database, Atlas's browser, the activity log and Privacy Mode, with a fix for each problem. "
                               "network=true also tests the internet. Use when something isn't working.",
                               {"type": "object", "properties": {"network": {"type": "boolean"}}, "required": []},
                               lambda a: Risk.READ, self_check, "system"),
            "export_diagnostics": Tool("export_diagnostics", "Write a diagnostics file (self-check plus the recent log) to the "
                                       "workspace with keys and personal details removed, for the user to send to whoever helps them.",
                                       {"type": "object", "properties": {}, "required": []}, lambda a: Risk.WRITE, export, "system"),
        }

    def _vision_available(self) -> bool:
        return self.router.override is not None or self.s.provider_for("vision", strict=True) is not None

    async def _vision(self, png: bytes, question: str) -> str:
        resp = await self.router.complete("vision", [Message("user", question, images=[png_data_url(png)])], strict=True,
                                          purpose="look at the screen", temperature=0.0)
        return resp.content

    def _offered(self, run: dict[str, Any]) -> list[Tool]:
        """The tools this run's model calls are offered: the core set plus the groups the request needs."""
        state = run["state"]
        if "tool_groups" not in state:
            state["tool_groups"] = sorted(groups_for(run["objective"], run["mode"]))
        return select(self.tools, set(state["tool_groups"]))

    # ------------------------------------------------------------------ events
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def _emit(self, event: str, **data: Any) -> None:
        evt = {"type": event, "ts": time.time(), **data}
        for q in list(self._subscribers):
            try:
                q.put_nowait(evt)
            except asyncio.QueueFull:
                pass

    def _step(self, run_id: str, kind: str, summary: str, payload: Any = None) -> None:
        self.db.add_step(run_id, kind, summary, payload or {})
        self._emit("step", run_id=run_id, step=kind, summary=summary)

    def _set_status(self, run_id: str, status: str, **fields: Any) -> None:
        self.db.update_run(run_id, status=status, **fields)
        self._emit("run", run_id=run_id, status=status)

    # ------------------------------------------------------------------ public API
    def _submit_part(self, task: str, *, agent: str, parent: str | None) -> str:
        """One part of a bigger job, handed to a specialist agent by the Strategy agent's delegate tool."""
        aut = "copilot"
        if parent and (p := self.db.get_run(parent)):
            aut = p.get("autonomy") or aut
        return self.submit(task, mode="fast", autonomy=aut, agent=agent, parent=parent)

    def submit(self, objective: str, *, mode: str = "auto", autonomy: str = "copilot", conversation_id: str | None = None,
               agent: str | None = None, parent: str | None = None) -> str:
        objective = objective.strip()
        if not objective:
            raise EngineError("Objective is empty.")
        if self.estop.active:
            raise EngineError("Emergency stop is engaged. Release it in the Security centre before starting new work.")
        chosen = route(objective) if mode == "auto" else Mode(mode)
        if chosen == Mode.EMERGENCY:
            self.emergency_stop("user via mode")
            raise EngineError("Emergency mode engaged: all work stopped.")
        profile = PROFILES[chosen]
        if not profile.available:
            raise EngineError(f"{chosen.value} mode is not available yet. {profile.note}")
        aut = Autonomy(autonomy)
        if chosen == Mode.AUTONOMOUS:
            aut = Autonomy.AUTONOMOUS
        if conversation_id is None:
            conversation_id = self.db.create_conversation(objective[:60])
        quick = self._quick_command(objective, aut) if mode == "auto" and agent is None else None
        if quick is not None:
            return self._submit_quick(objective, aut, conversation_id, *quick)
        history = [
            Message(role=m["role"], content=m["content"])
            for m in self.db.messages(conversation_id, limit=20)
            if m["role"] in ("user", "assistant")
        ]
        self.db.add_message(conversation_id, "user", objective)
        groups = groups_for(objective, chosen.value)
        if agent is not None:
            who = agentlib.AGENTS[agent]
            groups |= set(who.groups) - {agentlib.GROUP}
        elif chosen == Mode.AGENT:
            who = agentlib.AGENTS["strategy"]
        else:
            who = agentlib.pick(groups, len(objective.split()))
        if who is not None and who.key == "strategy" and parent is None and "delegate" in self.tools:
            groups.add(agentlib.GROUP)
        system = core_prompt(self.s.assistant_name, self.s.user_name, str(self.s.workspace), aut.value, profile.guidance, self.s.call_me,
                             memory=self.personal.brief(), now=time.strftime("%A %d %B %Y, %H:%M"),
                             talk_style=getattr(self.s, "talk_style", "normal")) + agentlib.instructions(who)
        messages = [Message("system", system), *history, Message("user", objective)]
        state = {
            "phase": "plan" if profile.plan else "act",
            "messages": [m.to_dict() for m in messages],
            "iterations": 0,
            "verify_rounds": 0,
            "tool_queue": [],
            "pending": None,
            "draft": None,
            "auto_routed": mode == "auto",
            "tool_calls": 0,
            "active_seconds": 0.0,
            "failures": {},
            "tool_groups": sorted(groups),
            "agent": who.key if who is not None else None,
            "parent": parent,
        }
        run_id = self.db.create_run(
            objective=objective, mode=chosen.value, autonomy=aut.value, conversation_id=conversation_id, state=state, status="queued"
        )
        self.audit.record("user", "run.submit", {"run_id": run_id, "mode": chosen.value, "autonomy": aut.value, "auto_routed": mode == "auto"})
        self._step(run_id, "start", f"Mode {chosen.value}{' (auto-selected)' if mode == 'auto' else ''}, autonomy {aut.value}"
                   + (f", {who.name}" if who is not None else ""), {"agent": who.key if who is not None else None, "parent": parent})
        self._start(run_id)
        return run_id

    # ------------------------------------------------------------------ quick commands (no AI call)
    def _quick_command(self, objective: str, aut: Autonomy) -> tuple[str, dict[str, Any]] | None:
        from . import quickcmd

        found = quickcmd.match(objective)
        if not found or found[0] not in self.tools:
            return None
        tool = self.tools[found[0]]
        try:
            risk = tool.risk(found[1])
        except Exception:  # noqa: BLE001 - odd arguments: let a brain handle it
            return None
        return found if decide(aut, risk) == Decision.ALLOW else None  # anything needing approval takes the normal path

    def _submit_quick(self, objective: str, aut: Autonomy, conversation_id: str, name: str, args: dict[str, Any]) -> str:
        self.db.add_message(conversation_id, "user", objective)
        run_id = self.db.create_run(objective=objective, mode="fast", autonomy=aut.value, conversation_id=conversation_id,
                                    state={"phase": "quick", "quick": {"tool": name, "args": args}}, status="queued")
        self.audit.record("user", "run.submit", {"run_id": run_id, "mode": "quick", "tool": name})
        self._step(run_id, "start", f"Quick command on this computer (no AI call): {name}")
        self._tasks[run_id] = asyncio.get_event_loop().create_task(self._drive_quick(run_id, name, args))
        return run_id

    async def _drive_quick(self, run_id: str, name: str, args: dict[str, Any]) -> None:
        self._set_status(run_id, "running")
        try:
            r = await self.tools[name].run(args)
            ok, out = r.ok, r.output
        except Exception as exc:  # noqa: BLE001 - reported, never hidden
            ok, out = False, f"That didn't work: {exc}"
        out = self.audit.redact(out)
        self._step(run_id, "tool", f"{name} {'ok' if ok else 'failed'}", {"tool": name, "args": args, "ok": ok})
        run = self.db.get_run(run_id) or {}
        state = run.get("state") or {}
        state["phase"] = "done"
        self.db.update_run(run_id, state=state, result=out, verification={"skipped": True, "quick": True})
        self._set_status(run_id, "completed" if ok else "failed", **({} if ok else {"error": out[:300]}))
        if run.get("conversation_id"):
            self.db.add_message(run["conversation_id"], "assistant", out, run_id)
        self.audit.record("assistant", "run.finish", {"run_id": run_id, "status": "completed" if ok else "failed", "quick": True})

    def _start(self, run_id: str) -> None:
        t = self._tasks.get(run_id)
        if t and not t.done():
            return
        self._control.pop(run_id, None)
        self._tasks[run_id] = asyncio.get_event_loop().create_task(self._drive(run_id))

    async def wait(self, run_id: str, timeout: float = 30.0) -> dict[str, Any]:
        t = self._tasks.get(run_id)
        if t:
            await asyncio.wait_for(asyncio.shield(t), timeout)
        return self.db.get_run(run_id) or {}

    def pause(self, run_id: str) -> None:
        run = self._require(run_id)
        if run["status"] in ACTIVE:
            self._control[run_id] = "pause"
            self.audit.record("user", "run.pause", {"run_id": run_id})

    def resume(self, run_id: str) -> None:
        run = self._require(run_id)
        if self.estop.active:
            raise EngineError("Emergency stop is engaged.")
        if run["status"] not in ("paused", "stopped"):
            raise EngineError(f"Run is {run['status']}; only paused or stopped runs can be resumed.")
        if (run["state"] or {}).get("pending") and run["state"]["pending"].get("decision") is None:
            self._set_status(run_id, "awaiting_approval")
            return
        self.audit.record("user", "run.resume", {"run_id": run_id})
        if (run["state"] or {}).get("waiting_for_brain"):
            run["state"].pop("waiting_for_brain", None)
            self.db.update_run(run_id, state=run["state"])
        self._set_status(run_id, "running")
        self._step(run_id, "resume", "Resumed from last checkpoint")
        self._start(run_id)

    def steer(self, run_id: str, text: str) -> str:
        """Change a running task by voice or text ("stop, use Edge instead"). The model reads it before its next step.

        A bare "stop" cancels. Anything else is passed on as the user's correction; the approval policy still checks
        every step that follows."""
        text = (text or "").strip()
        run = self._require(run_id)
        if not text:
            raise EngineError("Say what to change.")
        if run["status"] in TERMINAL:
            raise EngineError(f"That task is already {run['status']}.")
        if re.fullmatch(r"(please\s+)?(stop|cancel|never ?mind|forget it)[.! ]*", text, re.I):
            self.cancel(run_id)
            return "cancelled"
        self._steer.setdefault(run_id, []).append(text[:500])
        self._step(run_id, "steer", f"You said: {text[:200]}")
        self.audit.record("user", "run.steer", {"run_id": run_id, "text": text[:200]})
        if run["status"] == "paused":
            self.resume(run_id)
        return "queued"

    def cancel(self, run_id: str) -> None:
        run = self._require(run_id)
        if run["status"] in TERMINAL:
            return
        self._control[run_id] = "cancel"
        t = self._tasks.get(run_id)
        if t and not t.done():
            t.cancel()
        for a in self.db.list_approvals("pending"):
            if a["run_id"] == run_id:
                self.db.decide_approval(a["id"], "cancelled")
        self._set_status(run_id, "cancelled")
        self._step(run_id, "cancel", "Cancelled by user")
        self.audit.record("user", "run.cancel", {"run_id": run_id})

    def decide_approval(self, approval_id: str, approved: bool, arguments: dict[str, Any] | None = None, cancel: bool = False) -> None:
        """Approve, deny, approve with your changes (Modify), or cancel the whole task (Cancel)."""
        a = self.db.get_approval(approval_id)
        if not a:
            raise EngineError("Unknown approval.")
        if a["status"] != "pending":
            raise EngineError(f"Approval already {a['status']}.")
        run = self._require(a["run_id"])
        if cancel:
            approved, arguments = False, None
        if arguments is not None:
            if not approved:
                raise EngineError("Changes only apply when you approve.")
            arguments = self._modified_arguments(run, a, arguments)
        self.db.decide_approval(approval_id, "approved" if approved else "denied")
        self.audit.record("user", "approval.approve" if approved else "approval.deny", {"approval_id": approval_id, "tool": a["tool"], "run_id": run["id"]})
        state = run["state"]
        if state.get("pending") and state["pending"]["approval_id"] == approval_id:
            state["pending"]["decision"] = "approved" if approved else "denied"
            if arguments is not None:
                state["pending"]["call"]["arguments"] = arguments
                state["pending"]["modified"] = True
            self.db.update_run(run["id"], state=state)
        if arguments is not None:
            self.db.execute("UPDATE approvals SET arguments=? WHERE id=?", (json.dumps(arguments), approval_id))
            self.audit.record("user", "approval.modify", {"approval_id": approval_id, "tool": a["tool"], "run_id": run["id"]})
        verb = "Approved with your changes" if arguments is not None else "Approved" if approved else "Cancelled the task at" if cancel else "Denied"
        self._step(run["id"], "approval", f"{verb}: {a['tool']}", {"arguments": arguments} if arguments is not None else None)
        if cancel:
            self.cancel(run["id"])
            return
        if run["status"] == "awaiting_approval" and not self.estop.active:
            self._set_status(run["id"], "running")
            self._start(run["id"])

    def _modified_arguments(self, run: dict[str, Any], a: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
        """Your edits to a pending action: only fields the tool has, and the changed action must still be allowed."""
        tool = self.tools.get(a["tool"])
        if tool is None:
            raise EngineError("That tool is no longer available.")
        allowed = set((tool.parameters or {}).get("properties", {}))
        unknown = [k for k in changes if k not in allowed]
        if unknown:
            raise EngineError(f"{a['tool']} has no field {', '.join(unknown)}.")
        merged = {**a["arguments"], **changes}
        risk = tool.risk(merged)
        if inspect.isawaitable(risk):
            risk.close()  # type: ignore[union-attr]
            risk = Risk(a["risk"])
        if decide(Autonomy(run["autonomy"]), risk) == Decision.DENY:
            raise EngineError(f"With that change it becomes a {risk.value} action, which isn't allowed at this autonomy level.")
        return merged

    def emergency_stop(self, actor: str = "user") -> int:
        self.estop.engage()
        stopped = 0
        for run in self.db.list_runs(limit=500, statuses=(*ACTIVE, "awaiting_approval", "paused")):
            self._control[run["id"]] = "stop"
            t = self._tasks.get(run["id"])
            if t and not t.done():
                t.cancel()
            self._set_status(run["id"], "stopped")
            self._step(run["id"], "emergency", "Stopped by emergency stop")
            stopped += 1
        self.audit.record(actor, "emergency.engage", {"runs_stopped": stopped})
        self._emit("emergency", active=True)
        return stopped

    def release_emergency(self) -> None:
        self.estop.release()
        self.audit.record("user", "emergency.release", {})
        self._emit("emergency", active=False)

    def recover(self) -> list[str]:
        """Called at startup. Interrupted runs resume from their checkpoint (autonomous) or wait (others)."""
        resumed = []
        for run in self.db.list_runs(limit=500, statuses=ACTIVE):
            if run["autonomy"] == Autonomy.AUTONOMOUS.value and not self.estop.active:
                self._step(run["id"], "recover", "Restarted after interruption; resuming from checkpoint")
                self._set_status(run["id"], "running")
                self._start(run["id"])
                resumed.append(run["id"])
            else:
                self._set_status(run["id"], "paused")
                self._step(run["id"], "recover", "Interrupted by a restart. Resume to continue from the last checkpoint.")
        # Tasks that were waiting for a busy brain: carry on now if the wait is over, otherwise set the timer again.
        for run in self.db.list_runs(limit=200, statuses=("paused",)):
            w = (run["state"] or {}).get("waiting_for_brain")
            if not w:
                continue
            left = (w.get("until") or 0) - time.time()
            if left <= 0:
                self._auto_resume(run["id"])
                resumed.append(run["id"])
            elif left <= 6 * 3600:
                try:
                    asyncio.get_running_loop().call_later(left + 1.0, lambda rid=run["id"]: self._auto_resume(rid))
                except RuntimeError:
                    pass
        return resumed

    def _require(self, run_id: str) -> dict[str, Any]:
        run = self.db.get_run(run_id)
        if not run:
            raise EngineError("Unknown run.")
        return run

    # ------------------------------------------------------------------ driver
    async def _drive(self, run_id: str) -> None:
        try:
            while True:
                run = self._require(run_id)
                ctl = self._control.get(run_id)
                if ctl == "cancel" or run["status"] in TERMINAL:
                    return
                if ctl == "pause":
                    self._control.pop(run_id, None)
                    self._set_status(run_id, "paused")
                    self._step(run_id, "pause", "Paused at checkpoint")
                    return
                if self.estop.active:
                    self._set_status(run_id, "stopped")
                    return
                state = run["state"]
                phase = state["phase"]
                t0 = time.monotonic()
                if phase == "plan":
                    await self._plan(run)
                elif phase == "act":
                    waiting = not await self._act(run)
                    self._add_active(run_id, time.monotonic() - t0)
                    if waiting:
                        return  # waiting for approval
                    continue
                elif phase == "verify":
                    await self._verify(run)
                else:
                    return
                self._add_active(run_id, time.monotonic() - t0)
        except asyncio.CancelledError:
            return
        except ProviderError as exc:
            msg = str(exc)
            for secret in self.s.secret_values():
                msg = msg.replace(secret, "[REDACTED]")
            if getattr(exc, "kind", None) in _TRANSIENT:
                if not self._answer_without_brain(run_id, exc):
                    self._wait_for_brain(run_id, msg, exc)
            else:
                self._fail(run_id, msg)
        except Exception as exc:  # noqa: BLE001
            self._fail(run_id, f"Internal error: {type(exc).__name__}: {exc}")

    def _add_active(self, run_id: str, seconds: float) -> None:
        run = self.db.get_run(run_id)
        if run and run["state"]:
            run["state"]["active_seconds"] = run["state"].get("active_seconds", 0.0) + seconds
            self.db.update_run(run_id, state=run["state"])

    def _fail(self, run_id: str, error: str) -> None:
        self._set_status(run_id, "failed", error=error)
        self._step(run_id, "error", error[:300])
        self.audit.record("system", "run.failed", {"run_id": run_id, "error": error[:300]})
        run = self.db.get_run(run_id)
        if run and run["conversation_id"]:
            self.db.add_message(run["conversation_id"], "assistant", f"I couldn't finish this: {error}", run_id)

    def _answer_without_brain(self, run_id: str, exc: ProviderError) -> bool:
        """Every brain is at its limit, but the task may already have what the person asked for. Rather than leave them
        waiting, finish now: with the answer already written (only its check was skipped), or with the facts the tools
        returned, said plainly as unsummarised. Research reports still pause, since they need a brain to write them."""
        run = self.db.get_run(run_id)
        if not run or run["mode"] == "research":
            return False
        state = run["state"] or {}
        why = ("the AI brains are out of today's free allowance" if exc.kind == "quota_day"
               else "the free AI brains are at their per-minute limit")
        if state.get("phase") == "verify" and state.get("draft"):
            self._step(run_id, "brain_wait", f"Answer ready, but {why}, so it wasn't double-checked", {"kind": exc.kind})
            self._finish(self._require(run_id), {"skipped": True, "reason": f"not double-checked: {why}"})
            return True
        found = self._partial_findings(state)
        if state.get("phase") != "act" or not found:
            return False
        lines = found.splitlines()
        facts = [l for l in lines if not l.startswith("- Source") and ": http" not in l[:200]]
        links = [l for l in lines if l not in facts]
        # The facts first (that's what gets read out), the links after.
        state["draft"] = (f"Here's what I found. I couldn't summarise it because {why}, so these are the results as the "
                          f"tools gave them:\n" + "\n".join(facts + links))
        state["draft_by"] = {"provider": "none", "model": "none (tool results only)"}
        self.db.update_run(run_id, state=state)
        self._step(run_id, "brain_wait", f"Finished from the tool results because {why}", {"kind": exc.kind})
        self._finish(self._require(run_id), {"skipped": True, "reason": f"answered from tool results only: {why}"})
        return True

    def _wait_for_brain(self, run_id: str, msg: str, exc: ProviderError) -> None:
        """Every brain is busy or out of its allowance. Keep the task (nothing the person said is lost), tell them
        exactly what happened and what was already found, and pick it up again by itself when a brain is back."""
        run = self.db.get_run(run_id)
        if not run:
            return
        state = run["state"] or {}
        wait = exc.retry_after if exc.retry_after and exc.retry_after > 0 else None
        until = time.time() + wait if wait else None
        state["waiting_for_brain"] = {"kind": exc.kind, "message": msg[:600], "until": until, "at": time.time()}
        self.db.update_run(run_id, state=state, error=msg[:600])
        self._set_status(run_id, "paused")
        self._step(run_id, "brain_wait", msg[:300], {"kind": exc.kind, "resume_at": until, "tried": getattr(exc, "tried", [])})
        self.audit.record("system", "run.brain_unavailable", {"run_id": run_id, "kind": exc.kind, "retry_after": wait})
        found = self._partial_findings(state)
        when = (f" I'll carry on by myself at {time.strftime('%H:%M', time.localtime(until))}, or press Resume to try sooner."
                if until and wait <= 6 * 3600 else " Press Resume to try again when a brain is free.")
        if run["conversation_id"]:
            self.db.add_message(run["conversation_id"], "assistant",
                                f"I had to pause this task: {msg}{when} Your request and everything done so far are saved."
                                + (f"\n\nWhat I had found before pausing:\n{found}" if found else ""), run_id)
        if until and wait <= 6 * 3600:
            try:
                loop = asyncio.get_running_loop()
                loop.call_later(wait + 1.0, lambda: self._auto_resume(run_id))
            except RuntimeError:
                pass

    def _auto_resume(self, run_id: str) -> None:
        try:
            run = self.db.get_run(run_id)
        except sqlite3.ProgrammingError:  # the database was closed (Atlas shutting down): nothing to resume
            return
        if not run or run["status"] != "paused" or not (run["state"] or {}).get("waiting_for_brain") or self.estop.active:
            return
        state = run["state"]
        state.pop("waiting_for_brain", None)
        self.db.update_run(run_id, state=state)
        self._step(run_id, "resume", "A brain is free again; carrying on from the last checkpoint")
        self._set_status(run_id, "running")
        self._start(run_id)

    def resume_waiting(self) -> list[str]:
        """Resume tasks that were paused for a busy brain whose wait has passed (called at startup and by a timer)."""
        out = []
        for run in self.db.list_runs(limit=200, statuses=("paused",)):
            w = (run["state"] or {}).get("waiting_for_brain")
            if w and (w.get("until") or 0) <= time.time():
                self._auto_resume(run["id"])
                out.append(run["id"])
        return out

    @staticmethod
    def _partial_findings(state: dict[str, Any]) -> str:
        """What the task had gathered, without asking a model: the sources it read and the last results it saw."""
        lines: list[str] = []
        seen: set[str] = set()
        for src in state.get("sources") or []:
            if src["url"] not in seen:
                seen.add(src["url"])
                lines.append(f"- {src.get('title') or 'Source'}: {src['url']}")
        for m in state.get("messages") or []:
            if m.get("role") == "tool" and not (m.get("content") or "").startswith(("FAILED", "Error", "BLOCKED", "The user DENIED")):
                text = re.sub(r"<[^>]+>|SECURITY NOTE.*", " ", m["content"] or "", flags=re.S)
                text = re.sub(r"\s+", " ", text).strip()
                if text and m.get("name") not in ("more_tools", "current_time"):
                    lines.append(f"- {m.get('name')}: {text[:220]}{'…' if len(text) > 220 else ''}")
        return "\n".join(lines[-8:])

    def _note_sources(self, state: dict[str, Any], call: ToolCall, output: str, data: dict[str, Any]) -> None:
        """Keep a list of every web address a task actually read, so citations survive trimming and pauses."""
        if not any(k in call.name for k in ("browser", "read_link", "web", "search", "flight", "quote", "news")):
            return
        urls = []
        for src in data.get("sources") or []:  # web_research: only pages actually read count as read
            if isinstance(src, dict) and isinstance(src.get("url"), str) and src.get("read", True):
                urls.append(src["url"])
        if isinstance(call.arguments.get("url"), str):
            urls.append(call.arguments["url"])
        for k in ("url", "source_url"):
            if isinstance(data.get(k), str):
                urls.append(data[k])
        urls += _URL.findall(output[:4000])[:6]
        title = data.get("title") if isinstance(data.get("title"), str) else ""
        srcs = state.setdefault("sources", [])
        known = {x["url"] for x in srcs}
        for u in urls:
            u = u.rstrip(".,;")
            if u not in known and len(srcs) < 60:
                srcs.append({"url": u, "title": title[:120], "tool": call.name, "at": time.time()})
                known.add(u)

    def _waiting(self, run_id: str):
        def note(seconds: float, kind: str) -> None:
            why = "out of today's free allowance" if kind == "quota_day" else "at this minute's free limit"
            self._step(run_id, "brain_wait", f"Every AI brain is {why}; waiting {int(seconds) + 1} s, then carrying on", {"kind": kind})
            if run_id not in self._told_wait:
                # Said out loud once, so a spoken request never meets unexplained silence.
                self._told_wait.add(run_id)
                self._emit("speech", run_id=run_id, text=f"One moment. The free AI allowance is refilling, about {int(seconds) + 1} seconds.")
        return note

    def _messages(self, state: dict[str, Any]) -> list[Message]:
        return [Message.from_dict(m) for m in state["messages"]]

    async def _plan(self, run: dict[str, Any]) -> None:
        self._set_status(run["id"], "planning")
        offered = self._offered(run)
        tool_list = ", ".join(t.name for t in offered)
        others = sorted(set(GROUPS) & {t.category for t in self.tools.values()} - set(run["state"]["tool_groups"]))
        more = f"\nMore tool groups can be added with more_tools: {', '.join(others)}." if others else ""
        resp = await self.router.complete(
            PROFILES[Mode(run["mode"])].role,
            [Message("system", PLANNER), Message("user", f"Objective: {run['objective']}\n\nAvailable tools: {tool_list}{more}")],
            purpose="plan", json_mode=True, temperature=0.2, focus=run["objective"], on_wait=self._waiting(run["id"]),
        )
        plan = extract_json(resp.content) or {"steps": [resp.content.strip()[:500]], "uncertainty": "unknown (planner did not return JSON)"}
        state = run["state"]
        state["phase"] = "act"
        plan_text = "\n".join(f"{i + 1}. {step}" for i, step in enumerate(plan.get("steps", [])))
        state["messages"][0]["content"] += f"\n\nYour plan for the current objective:\n{plan_text}"
        self.db.update_run(run["id"], plan=plan, state=state, status="running")
        self._step(run["id"], "plan", f"Plan with {len(plan.get('steps', []))} steps", plan)

    async def _act(self, run: dict[str, Any]) -> bool:
        """One act iteration. Returns False when the run must wait for a human."""
        rid = run["id"]
        state = run["state"]
        if run["status"] != "running":
            self._set_status(rid, "running")

        # 1. Finish any tool calls queued from the last model turn (or one a crash interrupted).
        if state.get("pending") or state.get("tool_queue") or state.get("in_flight"):
            return await self._drain_tools(run)

        # 2. Is the approach failing? (adaptive recovery: change strategy, or stop and report the blocker)
        iv = recovery.assess(state)
        if iv is not None:
            recovery.mark(state, iv)
            self._step(rid, "recovery", iv.note()[:300], iv.as_dict())
            self.audit.record("system", "run.recovery", {"run_id": rid, "kind": iv.kind, "tool": iv.tool})
            if iv.kind == "give_up":
                state["draft"] = recovery.blocker_report(state, self._partial_findings(state))
                state["draft_by"] = {"provider": "none", "model": "none (Atlas recovery)"}
                self.db.update_run(rid, state=state)
                self._finish(self._require(rid), {"complete": False, "confidence": 1.0, "issues": [iv.reason],
                                                  "recovery": iv.as_dict()})
                return True
            state["messages"].append(Message("user", iv.note()).to_dict())
            self.db.update_run(rid, state=state)

        # 3. Ask the model for the next move (within the run's limits).
        limit = self._limit_hit(state)
        if limit:
            state["draft"] = (
                f"I stopped because the {limit} was reached before the task was finished. "
                "Here is where things stand; the work is incomplete."
            )
            self._step(rid, "limit", f"Stopped: {limit} reached")
            state["phase"] = "verify"
            self.db.update_run(rid, state=state)
            return True
        said = self._steer.pop(rid, [])
        if said:
            for t in said:
                state["messages"].append(Message("user", f"[The user, while this task was running] {t}\n"
                                                 "Change course to follow this. If it conflicts with the plan, the user's words win.").to_dict())
        profile = PROFILES[Mode(run["mode"])]
        speech = _SentenceStream(lambda text: self._emit("speech", run_id=rid, text=text))
        # on_text: the app starts speaking at the first full sentence.
        offered = self._offered(run)
        # With results already in hand, don't sit waiting long for a busy brain: a plain answer from them beats silence.
        resp = await self.router.complete(profile.role, self._messages(state), purpose="act", on_text=speech.feed,
                                          tools=[t.spec() for t in offered], focus=run["objective"], on_wait=self._waiting(rid),
                                          max_wait=20.0 if run["mode"] != "research" and self._partial_findings(state) else None)
        if resp.tool_calls:
            speech.drop()  # words said before a tool call are thinking out loud; the answer comes later
        else:
            speech.flush()
        state["iterations"] += 1
        assistant = Message("assistant", resp.content, tool_calls=resp.tool_calls)
        state["messages"].append(assistant.to_dict())
        if resp.tool_calls:
            state["tool_queue"] = [tc.__dict__ for tc in resp.tool_calls]
            self.db.update_run(rid, state=state)
            self._step(rid, "think", resp.content[:300] or f"Calling {', '.join(tc.name for tc in resp.tool_calls)}", {"model": resp.model, "provider": resp.provider})
            return await self._drain_tools(self._require(rid))
        if (_REFUSAL.search(resp.content or "") and not state.get("tool_calls") and not state.get("nudged")
                and any(t.name not in CORE for t in offered)):
            # Gave up without trying, though tools that could do it were offered. One nudge to actually try.
            state["nudged"] = True
            names = ", ".join(t.name for t in offered if t.name not in CORE)[:400]
            state["messages"].append(Message("user", "[Atlas] Don't give up before trying. You have working tools for this: "
                                             f"{names}. Use them to find what you can (live web pages count), then report what "
                                             "you actually found, with sources. Only if the tools fail, say exactly what failed "
                                             "and offer alternatives.").to_dict())
            self.db.update_run(rid, state=state)
            self._step(rid, "situation", "The model declined without trying its tools; asked it to try", {"reply": resp.content[:300]})
            return True
        if _REFUSAL.search(resp.content or "") and state.get("nudged") and not state.get("tool_calls"):
            # Still refused after the nudge, without trying anything: say so plainly rather than pass it off as checked.
            resp.content = (resp.content or "").rstrip() + ("\n\n(Atlas note: the AI model declined twice without using its "
                                                            "tools, so nothing was looked up. Try again, or ask for a specific source.)")
            self._step(rid, "situation", "The model declined again after the nudge; told the person nothing was looked up", {})
        state["draft"] = resp.content
        state["draft_by"] = {"provider": resp.provider, "model": resp.model}
        # A plain answer with no tool work has nothing to check against; skipping the check saves a whole model call.
        # But a reply that claims it did something without using a tool is exactly what the checker must catch.
        verify = profile.verify and (state.get("tool_calls", 0) > 0 or state.get("verify_rounds", 0) > 0
                                       or bool(_CLAIMS_ACTION.search(resp.content or "")))
        state["phase"] = "verify" if verify else "done"
        self.db.update_run(rid, state=state)
        self._step(rid, "draft", resp.content[:300], {"model": resp.model, "provider": resp.provider})
        if not verify:
            why = f"{run['mode']} mode does not verify" if not profile.verify else "no tools were used, so there was nothing to check"
            self._finish(self._require(rid), {"skipped": True, "reason": why})
        return True

    async def _drain_tools(self, run: dict[str, Any]) -> bool:
        rid = run["id"]
        state = run["state"]
        aut = Autonomy(run["autonomy"])
        if state.get("in_flight"):
            self._interrupted(rid, state)
        while state.get("pending") or state.get("tool_queue"):
            if self._control.get(rid) or self.estop.active:
                self.db.update_run(rid, state=state)
                return True  # driver loop handles pause/cancel/stop
            if state.get("pending"):
                p = state["pending"]
                if p.get("decision") is None:
                    self.db.update_run(rid, state=state)
                    self._set_status(rid, "awaiting_approval")
                    return False
                call = ToolCall(**p["call"])
                state["pending"] = None
                if p["decision"] == "approved":
                    self._begin(rid, state, call, Risk(p["risk"]))
                    content = await self._execute(rid, call, Risk(p["risk"]), approved=True, state=state)
                    state["in_flight"] = None
                else:
                    content = "The user DENIED this action. Do not retry it; continue without it or explain what you'd need."
                    self._step(rid, "tool_denied", f"{call.name} denied by user")
                state["messages"].append(Message("tool", content, tool_call_id=call.id, name=call.name).to_dict())
                self.db.update_run(rid, state=state)
                continue

            call = ToolCall(**state["tool_queue"].pop(0))
            tool = self.tools.get(call.name)
            if tool is None:
                content = f"Error: there is no tool named {call.name}."
            elif "__invalid_json__" in call.arguments:
                content = "Error: the tool arguments were not valid JSON. Try again."
            else:
                risk = tool.risk(call.arguments)
                if inspect.isawaitable(risk):
                    risk = await risk
                decision = decide(aut, risk)
                if decision == Decision.DENY:
                    content = f"Not permitted at autonomy level '{aut.value}' (risk: {risk.value}). Recommend the action to the user instead of doing it."
                    self._step(rid, "tool_blocked", f"{call.name} blocked ({risk.value}) in {aut.value}")
                    self.audit.record("policy", "tool.blocked", {"run_id": rid, "tool": call.name, "risk": risk.value})
                elif decision == Decision.ASK:
                    reason = f"{tool.name} is a {risk.value} action"
                    aid = self.db.create_approval(rid, call.name, call.arguments, risk.value, reason)
                    state["pending"] = {"call": call.__dict__, "approval_id": aid, "risk": risk.value, "decision": None}
                    self.db.update_run(rid, state=state)
                    self._set_status(rid, "awaiting_approval")
                    self._step(rid, "approval_requested", f"Needs approval: {call.name} ({risk.value})", {"approval_id": aid, "arguments": call.arguments})
                    self.audit.record("policy", "approval.requested", {"run_id": rid, "approval_id": aid, "tool": call.name, "risk": risk.value})
                    self._emit("approval", run_id=rid, approval_id=aid)
                    return False
                else:
                    self._begin(rid, state, call, risk)
                    content = await self._execute(rid, call, risk, approved=False, state=state)
                    state["in_flight"] = None
            state["messages"].append(Message("tool", content, tool_call_id=call.id, name=call.name).to_dict())
            self.db.update_run(rid, state=state)
        return True

    # Actions that are harmless to run twice. Anything else is written down before it starts (see _begin).
    REPEAT_SAFE = (Risk.READ, Risk.EXECUTE_SAFE)

    def _begin(self, rid: str, state: dict[str, Any], call: ToolCall, risk: Risk) -> None:
        """Write-ahead for actions that change something: record the call as in flight (and the queue without it) in the
        database *before* it runs. If Atlas dies while it runs, the restart finds it and does not run it again."""
        if risk in self.REPEAT_SAFE:
            return
        state["in_flight"] = {"call": call.__dict__, "risk": risk.value, "at": time.time()}
        self.db.update_run(rid, state=state)

    def _interrupted(self, rid: str, state: dict[str, Any]) -> None:
        """A restart found an action that was running when Atlas stopped. It may or may not have happened, so it is
        never repeated automatically: the model is told to look first, and the person can see it in the steps."""
        f = state.pop("in_flight")
        call = ToolCall(**f["call"])
        self._step(rid, "recover", f"{call.name} was running when Atlas stopped; not repeated automatically",
                   {"tool": call.name, "arguments": call.arguments, "risk": f.get("risk")})
        self.audit.record("system", "tool.interrupted", {"run_id": rid, "tool": call.name, "risk": f.get("risk")})
        state["messages"].append(Message("tool", (
            f"INTERRUPTED: Atlas stopped while this {f.get('risk')} action was running, so it may or may not have "
            "happened. It was NOT repeated. Check the current state with a read-only tool before doing anything else, "
            "and if it is unclear, tell the user exactly what to check rather than repeating it."),
            tool_call_id=call.id, name=call.name).to_dict())
        state["in_flight"] = None
        self.db.update_run(rid, state=state)

    def _limit_hit(self, state: dict[str, Any]) -> str | None:
        if state["iterations"] >= self.s.max_iterations:
            return f"step limit ({self.s.max_iterations} model turns)"
        if state.get("tool_calls", 0) >= self.s.max_tool_calls:
            return f"action limit ({self.s.max_tool_calls} tool calls)"
        if state.get("active_seconds", 0.0) >= self.s.max_run_seconds:
            return f"time limit ({int(self.s.max_run_seconds)} s)"
        return None

    @staticmethod
    def _call_key(call: ToolCall) -> str:
        return call.name + ":" + json.dumps(call.arguments, sort_keys=True, default=str)

    async def _execute(self, rid: str, call: ToolCall, risk: Risk, approved: bool, state: dict[str, Any]) -> str:
        """Run one tool. Mutates `state` (counters, failure memory); the caller checkpoints it."""
        tool = self.tools[call.name]
        key = self._call_key(call)
        fails = state.setdefault("failures", {})
        if fails.get(key, 0) >= self.s.max_same_failure:
            self._step(rid, "tool_blocked", f"{call.name} not retried: the identical action already failed {fails[key]} times")
            out = (f"BLOCKED: this exact action already failed {fails[key]} times. Do not repeat it. "
                   "Investigate why (observe the current state) and choose a different approach, or explain what is blocking you.")
            recovery.record(state, call.name, call.arguments, False, out)
            return out
        if call.name in (state.get("avoid") or []):
            self._step(rid, "tool_blocked", f"{call.name} set aside for this task: it kept failing")
            out = (f"BLOCKED: {call.name} kept failing in this task and has been set aside. Use a different tool or "
                   "approach, or tell the user what didn't work.")
            recovery.record(state, call.name, call.arguments, False, out)
            return out
        started = time.time()
        data: dict[str, Any] = {}
        token = agentlib.set_current_run(rid)
        try:
            result = await tool.run(call.arguments)
            ok, output, data = result.ok, result.output, result.data
        except (ToolError, ComputerError) as exc:
            ok, output = False, f"Error: {exc}"
        except NoProviderConfigured as exc:
            ok, output = False, f"Error: {exc}"
        except Exception as exc:  # noqa: BLE001
            ok, output = False, f"Error: {type(exc).__name__}: {exc}"
        finally:
            agentlib.reset_current_run(token)
        ms = int((time.time() - started) * 1000)
        output = self.audit.redact(output)  # a key in tool output never reaches the model or the step log
        state["tool_calls"] = state.get("tool_calls", 0) + 1
        situation = None
        if not ok:
            fails[key] = fails.get(key, 0) + 1
            situation = classify(call.name, output, set(self.tools))
        before = len(state.get("sources") or [])
        if ok:
            self._note_sources(state, call, output, data or {})
        recovery.record(state, call.name, call.arguments, ok, output, len(state.get("sources") or []) - before)
        if ok and isinstance(data.get("skill"), dict):
            state["skill"] = data["skill"]  # this task is running a saved skill: its outcome is counted for that version
        if ok and data.get("add_groups"):
            state["tool_groups"] = sorted(set(state.get("tool_groups") or []) | set(data["add_groups"]))
        extra = {k: data[k] for k in ("screenshot_id", "verified", "changes", "window", "call_card") if k in data}
        self._step(rid, "tool", f"{call.name} {'ok' if ok else 'failed'} ({ms} ms)" + ("" if data.get("verified", "n/a") == "n/a" else f", verified: {data.get('verified')}"),
                   {"tool": call.name, "arguments": call.arguments, "ok": ok, "output": output[:2000], "risk": risk.value, "approved": approved, "category": tool.category, **extra})
        self.audit.record("assistant", "tool.call", {"run_id": rid, "tool": call.name, "risk": risk.value, "ok": ok, "approved_by_user": approved, "arguments": call.arguments})
        if situation is not None:
            self._step(rid, "situation", f"{call.name}: {situation.kind.replace('_', ' ')}", situation.as_dict())
            return f"FAILED. {output}\n{situation.note()}"
        return output if ok else f"FAILED. {output}"

    async def _verify(self, run: dict[str, Any]) -> None:
        rid = run["id"]
        state = run["state"]
        self._set_status(rid, "verifying")
        observations = [
            f"[{m['name']}] {m['content'][:1500]}" for m in state["messages"] if m["role"] == "tool"
        ] or ["(no tools were used)"]
        resp = await self.router.complete(
            "reasoning",
            [
                Message("system", VERIFIER),
                Message(
                    "user",
                    f"Objective: {run['objective']}\n\nPlan: {json.dumps(run.get('plan'))}\n\n"
                    f"Tool observations:\n" + "\n".join(observations[-12:]) + f"\n\nDraft answer:\n{state['draft']}",
                ),
            ],
            purpose="check", json_mode=True, temperature=0.0, focus=run["objective"], on_wait=self._waiting(rid),
            max_wait=None if run["mode"] == "research" else 10.0,  # the answer is written: don't hold it back long for a check
            prefer_not=(state.get("draft_by") or {}).get("provider"),
        )
        verdict = extract_json(resp.content) or {"complete": False, "confidence": 0.0, "issues": ["Verifier returned no JSON; result is unverified."]}
        drafted = state.get("draft_by") or {}
        verdict["checked_by"] = {"provider": resp.provider, "model": resp.model,
                                 "independent": bool(drafted.get("provider")) and resp.provider != drafted.get("provider")}
        verdict["drafted_by"] = drafted
        cites = await self._check_citations(run, state)
        if cites is not None:
            verdict["citations"] = cites
            if not cites.get("ok", True):
                verdict["complete"] = False
                verdict["issues"] = list(verdict.get("issues") or []) + [cites["summary"]]
        complete = bool(verdict.get("complete"))
        who = verdict["checked_by"]
        by = f", checked by {who['provider']}" + (" (a different brain from the one that wrote it)" if who["independent"] else "")
        self._step(rid, "verify", f"Verifier: {'complete' if complete else 'not complete'} (confidence {verdict.get('confidence')}){by}", verdict)
        if not complete and state["verify_rounds"] < 1 and state["iterations"] < self.s.max_iterations:
            state["verify_rounds"] += 1
            state["phase"] = "act"
            issues = "; ".join(map(str, verdict.get("issues") or [])) or "unspecified"
            note = f"[Verifier feedback] The answer is not complete: {issues}. Fix this, or state clearly what is unfinished."
            if cites is not None and not cites.get("ok", True):
                from .citecheck import feedback
                note += "\n\n" + feedback(cites)
            state["messages"].append(Message("user", note).to_dict())
            self.db.update_run(rid, state=state, status="running")
            return
        self._finish(self._require(rid), verdict)

    async def _check_citations(self, run: dict[str, Any], state: dict[str, Any]) -> dict[str, Any] | None:
        """Research answers: check every cited claim against the page Atlas read (see citecheck)."""
        if run["mode"] != Mode.RESEARCH.value or not state.get("draft"):
            return None
        from . import citecheck

        try:
            report = await citecheck.check(self.router, state["draft"], state["messages"],
                                           prefer_not=(state.get("draft_by") or {}).get("provider"), on_wait=self._waiting(run["id"]))
        except Exception as exc:  # noqa: BLE001 - a failed check is reported, never blocks the answer
            report = {"claims": [], "ok": True, "error": str(exc)[:200], "summary": "Citations couldn't be checked this time."}
        if report is not None:
            self._step(run["id"], "citations", report["summary"], report)
        return report

    def _finish(self, run: dict[str, Any], verdict: dict[str, Any]) -> None:
        rid = run["id"]
        state = run["state"]
        state["phase"] = "done"
        complete = verdict.get("complete", True) if not verdict.get("skipped") else True
        answer = state.get("draft") or ""
        status = "completed" if complete else "incomplete"
        self.db.update_run(rid, state=state, result=answer, verification=verdict)
        self._set_status(rid, status)
        self._step(rid, "finish", f"Run {status}")
        if run["conversation_id"]:
            self.db.add_message(run["conversation_id"], "assistant", answer, rid)
        self.audit.record("assistant", "run.finish", {"run_id": rid, "status": status})
        self._keep_episode(run, answer, status)
        self._learn(rid, state, status)

    def _learn(self, rid: str, state: dict[str, Any], status: str) -> None:
        """Skills learn from outcomes: a skill's run counts toward its trust; a clean multi-step task becomes a
        *proposed* skill the person can accept in the app (never used before they do)."""
        try:
            run = self._require(rid)
            skill = state.get("skill")
            if not skill:
                m = re.match(r'Run my "(.+?)" routine', run.get("objective") or "")
                r = self.routines.find_exact(m.group(1)) if m else None
                skill = {"name": r["name"], "version": r.get("version", 1)} if r else None
            if skill:
                self.routines.outcome(skill["name"], int(skill.get("version", 1)), status)
            elif status == "completed":
                p = self.routines.propose_from_run(run, self.db.steps(rid))
                if p is not None:
                    self._step(rid, "skill_proposed", f"Proposed a reusable skill \"{p['name']}\" ({len(p['steps'])} steps); "
                               "it is used only if you accept it", {"proposal": p["id"]})
        except Exception:  # noqa: BLE001 - learning must never fail the task
            pass

    def _keep_episode(self, run: dict[str, Any], answer: str, status: str) -> None:
        """Episodic memory: a finished task is kept as a short memory ("on 27 Nov you asked ... I found ..."), so
        "what did we find about flights last week?" can be recalled by meaning later. Helper parts of a job, Privacy
        Mode and empty answers are not kept."""
        state = run.get("state") or {}
        if state.get("parent") or not answer.strip() or privacy_on(self.db):
            return
        objective = (run.get("objective") or "").strip()
        when = time.strftime("%a %d %b %Y %H:%M", time.localtime())
        text = f"{when}: you asked \"{objective[:300]}\". {'Answer' if status == 'completed' else 'Unfinished answer'}: {answer.strip()[:900]}"
        try:
            m = self.personal.remember(text, "episode", objective[:120])
            meaning = getattr(self.personal, "meaning", None)
            if meaning is not None:
                asyncio.get_running_loop().create_task(meaning.index_new(m["id"]))
        except Exception:  # noqa: BLE001 - keeping the episode must never fail the task
            pass
