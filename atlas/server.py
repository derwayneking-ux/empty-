"""The local web server behind Atlas's window. It listens on 127.0.0.1 only.

Guards: requests must name this computer as the host (stops DNS-rebinding pages); anything that changes something
needs the x-atlas-client header, which a web page on another site cannot send without the browser asking first; and
no other site is allowed to read the answers (no CORS headers are sent at all).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
from datetime import datetime
import os
import sys
import re
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field, field_validator

from . import __version__, brains, builtin, talkstyle
from .agent import Assistant
from .builtin import Memory, build_builtin_tools, workspace
from .computer import build_computer_tools, diagnose, system_status
from .productivity import Reminders, build_productivity_tools, parse_when, when_text
from .missions import Missions
from . import backup
from .backup import Todos, build_todo_tools
from .life import Store, build_life_tools
from .story import Bible, build_story_tools
from .triggers import Triggers, build_trigger_tools, event_of
from .studio import build_studio_tools
from .notes import build_notes_tools
from .library import build_library_tools
from .covers import build_cover_tools
from .home import build_home_tools
from .audiobook import build_audio_tools
from .clipboard import ClipboardHistory, build_clipboard_tools
from .pictures import Pictures, build_picture_tools
from .telegram import Telegram
from .meaning import Meaning
from .stt import build_stt_tools
from .ebook import build_ebook_tools, build_prepublish_tools
from .ocr import build_ocr_tools
from .mixing import build_mixing_tools
from .vault import build_vault_tools, check_folder
from .appcards import build_appcard_tools
from .dubbing import build_dubbing_tools
from .video import build_video_tools
from .browser import build_browser_tools
from .appskills import build_appskill_tools
from .analyst import build_analyst_tools
from .suggest import health_alert_shown, suggestions
from .usage import Usage, install as install_usage
from .extras import Guardian, build_extra_tools
from .sources import build_source_tools
from .daily import Calendar, build_daily_tools, recipients, today_text
from .software import build_software_tools
from .uia import build_uia_tools
from .local_models import build_local_model_tools, installed as local_installed
from .watch import Watches, build_watch_tools
from .knowledge import (Benchmark, Contacts, Decisions, ToolRecord, Workflows, build_knowledge_tools, knowledge_graph,
                        proposals, vault_search)
from .security import LADDER, Risk, TRUSTABLE
from .tools import Tool, ToolResult, _obj
from .config import PROVIDERS, Settings, data_dir, quiet_now, write_private
from .llm import LLMError
from .mcp import PRESETS, McpError, McpRegistry, build_mcp_tools, preset_config
from .security import redact
from .tools import ToolError

UI_DIR = Path(__file__).resolve().parent / "ui"


class ChatBody(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    council: bool = False
    debate: bool = False


class EraseBody(BaseModel):
    what: list[str] = Field(min_length=1, max_length=20)


ERASABLE = {
    "memory": ["memory.json", "memory_vectors.json"], "conversations": ["conversation.json", "conversations"],
    "file_versions": ["versions"], "screenshots": ["screenshots"], "reminders": ["reminders.json"],
    "missions": ["missions"], "watches": ["watches.json"], "activity": ["activity.log"],
    "decisions": ["decisions.json"], "contacts": ["contacts.json"], "workflows": ["workflows.json"],
    "tool_record": ["tool_record.json", "benchmark.json"], "calendar": ["calendar.json"],
    "camera": ["camera", "pictures.json"], "todos": ["todos.json"], "backups": ["backups"],
    "spending_habits_ideas": ["spending.json", "habits.json", "ideas.json"],
    "journal_goals": ["journal.json", "goals.json"], "feedback": ["feedback.json"],
    "story_bible": ["story.json"], "writing_style": ["style.json"], "telegram_pairing": ["telegram.json"], "offline_library": ["library"], "triggers": ["triggers.json"],
    "ai_usage": ["usage.json", "trust.json"],
}


class CameraBody(BaseModel):
    image: str = Field(min_length=30, max_length=15_000_000)  # a data: URL from the window's camera snapshot
    question: str = Field("What do you see?", max_length=2000)


def camera_png(raw: bytes) -> tuple[bytes, list[int]]:
    """Check a camera picture, shrink it, drop its metadata, keep a copy, and return it as PNG for the AI."""
    import io

    from PIL import Image

    img = Image.open(io.BytesIO(raw))
    if img.format not in ("PNG", "JPEG", "WEBP"):
        raise ValueError("format")
    img = img.convert("RGB")
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    d = data_dir() / "camera"
    d.mkdir(parents=True, exist_ok=True)
    (d / time.strftime("%Y%m%d-%H%M%S.png")).write_bytes(buf.getvalue())
    return buf.getvalue(), list(img.size)


def daily_recipients_ok(addr: str) -> bool:
    try:
        return len(recipients(addr)) == 1
    except ToolError:
        return False


class EventBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    when: str = Field(min_length=1, max_length=80)
    minutes: float = Field(60, gt=0, le=60 * 24 * 14)
    location: str = Field("", max_length=200)


class PhoneBody(BaseModel):
    on: bool
    port: int | None = Field(None, ge=1024, le=65535)


class DeviceBody(BaseModel):
    can_approve: bool | None = None
    can_view_screen: bool | None = None


class ConsentBody(BaseModel):
    signature: str = Field(max_length=80)
    label: str = Field("", max_length=40)
    variety: str = Field(max_length=60)
    place: str = Field("", max_length=60)
    age: str = Field(max_length=20)
    agree: bool
    share: bool = False
    guardian: str = Field("", max_length=80)


class RecordingBody(BaseModel):
    prompt: str = Field(max_length=10)
    mime: str = Field(max_length=60)
    data: str = Field(max_length=21_000_000)
    said: str = Field("", max_length=500)
    seconds: float = Field(0, ge=0, le=600)


class MailBody(BaseModel):
    host: str = Field("", max_length=200, pattern=r"^[A-Za-z0-9.-]*$")
    port: int = Field(587, ge=1, le=65535)
    security: str = Field("starttls", pattern="^(starttls|ssl|none)$")
    user: str = Field("", max_length=200)
    from_addr: str = Field("", max_length=200)
    imap_host: str = Field("", max_length=200, pattern=r"^[A-Za-z0-9.-]*$")  # incoming, for reading and drafts
    imap_port: int = Field(993, ge=1, le=65535)
    password: str | None = Field(None, max_length=400)  # None keeps the saved one; "" removes it


class WorkflowBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class MissionBody(BaseModel):
    objective: str = Field(min_length=1, max_length=2000)


class DecideBody(BaseModel):
    allow: bool


class SettingsBody(BaseModel):
    assistant_name: str | None = Field(default=None, min_length=1, max_length=40)
    call_me: str | None = Field(default=None, max_length=40)
    talk_style: str | None = Field(default=None, pattern="^(normal|terse|ultra|teach)$")
    provider: str | None = Field(default=None, max_length=20)
    model: str | None = Field(default=None, max_length=120, pattern=r"^[A-Za-z0-9._:/@-]*$")
    voice_replies: bool | None = None
    verify_answers: bool | None = None
    simulate: bool | None = None
    quiet_start: str | None = Field(default=None, pattern=r"^$|^([01]?\d|2[0-3]):[0-5]\d$")
    quiet_end: str | None = Field(default=None, pattern=r"^$|^([01]?\d|2[0-3]):[0-5]\d$")
    home_place: str | None = Field(default=None, max_length=120)
    guest: bool | None = None
    proactivity: str | None = Field(default=None, pattern="^(quiet|normal|eager)$")
    clipboard_history: bool | None = None
    offline: bool | None = None
    speed: str | None = Field(default=None, pattern="^(fast|balanced|best)$")
    private_chat: bool | None = None
    mission_budget: int | None = Field(default=None, ge=0, le=100_000_000)
    reply_language: str | None = Field(default=None, max_length=30)
    notes_folder: str | None = Field(default=None, max_length=400)
    restore_points: bool | None = None
    role_brains: dict[str, str] | None = None

    @field_validator("role_brains")
    @classmethod
    def _known_roles(cls, v):
        if v is None:
            return v
        roles = {"researcher", "writer", "operator", "analyst", "editor"}
        if any(k not in roles for k in v) or any(x and x not in PROVIDERS for x in v.values()):
            raise ValueError("Specialists: " + ", ".join(sorted(roles)) + "; brains: " + ", ".join(PROVIDERS))
        return {k: x for k, x in v.items() if x}

    @field_validator("reply_language")
    @classmethod
    def _known_language(cls, v):
        from .config import LANGUAGES

        if v not in (None, "") and v not in LANGUAGES:
            raise ValueError("Choose one of: " + ", ".join(LANGUAGES))
        return v
    daily_token_cap: int | None = Field(default=None, ge=0, le=1_000_000_000)
    daily_limits: dict[str, int] | None = None
    prices: dict[str, float] | None = None

    @field_validator("daily_limits", "prices")
    @classmethod
    def _known_brains(cls, v):
        if v is None:
            return v
        if any(k not in PROVIDERS for k in v) or any(not (0 <= x <= 1_000_000) for x in v.values()):
            raise ValueError("Known AI brains only, with a number from 0 to 1,000,000.")
        return {k: x for k, x in v.items() if x > 0}


class HomeBody(BaseModel):
    url: str = Field(default="", max_length=200, pattern=r"^$|^https?://[A-Za-z0-9.:\[\]_-]+(/[A-Za-z0-9._/-]*)?$")
    token: str | None = Field(default=None, max_length=600, pattern=r"^[\x21-\x7e]*$")  # None keeps the saved one


class TelegramBody(BaseModel):
    token: str = Field(max_length=200, pattern=r"^$|^\d{5,15}:[A-Za-z0-9_-]{30,80}$")  # "" removes it


class WriteBody(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[\w ,.'()&-]+$")
    text: str = Field(default="", max_length=2_000_000)


class WriteHelpBody(BaseModel):
    text: str = Field(max_length=200_000)
    kind: str = Field(default="continue", pattern="^(continue|critique)$")


class CloudBody(BaseModel):
    path: str = Field(default="", max_length=400)  # one of the detected cloud folders, or "" for the usual place


class TrialBody(BaseModel):
    provider: str = Field(max_length=20)
    model: str = Field(default="", max_length=120, pattern=r"^[A-Za-z0-9._:/@-]*$")


class TrustBody(BaseModel):
    tool: str = Field(max_length=40)
    trusted: bool


class MemoryBody(BaseModel):
    privacy: str | None = Field(default=None, pattern="^(any|local|me)$")
    important: bool | None = None


class FeedbackBody(BaseModel):
    good: bool
    answer: str = Field(default="", max_length=2000)
    question: str = Field(default="", max_length=2000)
    note: str = Field(default="", max_length=500)


class SyncBody(BaseModel):
    direction: str = Field(pattern="^(push|pull)$")
    folder: str | None = Field(default=None, max_length=400)


class ImportBody(BaseModel):
    zip: str = Field(min_length=20, max_length=90_000_000)  # an Atlas export, base64


class KeyBody(BaseModel):
    provider: str
    key: str = Field(max_length=400, pattern=r"^[\x21-\x7e]*$")  # one line, no spaces; "" removes the key


class McpImportBody(BaseModel):
    text: str = Field(min_length=1, max_length=100_000)


class McpEnabledBody(BaseModel):
    enabled: bool


class McpPresetBody(BaseModel):
    name: str = Field("", pattern=r"^[A-Za-z0-9_.-]{0,40}$")
    values: dict[str, str] = Field(default_factory=dict)


class Audit:
    """A plain log of what Atlas did, with keys removed."""

    MAX_BYTES = 2 * 1024 * 1024

    def __init__(self, path: Path, secrets):
        self.path, self.secrets = path, secrets
        self.listeners: list[Any] = []  # the event bus: triggers listen to what happens

    def __call__(self, action: str, detail: dict[str, Any]) -> None:
        self._write(action, detail)
        for listen in list(self.listeners):
            try:
                listen(action, detail)
            except Exception:  # noqa: BLE001 - a listener must never break the log
                pass

    def _write(self, action: str, detail: dict[str, Any]) -> None:
        line = json.dumps({"at": time.time(), "action": action, "detail": detail}, default=str)
        try:
            # Keep the log small: past 2 MB, the older half is dropped.
            if self.path.exists() and self.path.stat().st_size > self.MAX_BYTES:
                kept = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
                write_private(self.path, "\n".join(kept[len(kept) // 2:]) + "\n")
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(redact(line, self.secrets()) + "\n")
        except OSError:
            pass

    def tail(self, n: int = 100) -> list[dict[str, Any]]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()[-n:]
        except OSError:
            return []
        out = []
        for ln in reversed(lines):
            try:
                out.append(json.loads(ln))
            except ValueError:
                continue
        return out


_DISCONNECTS = (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)


def quiet_disconnects(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """A client that drops its connection (the window closing, a browser tab, a test) is normal, not an error. On
    Windows, asyncio reports it as a ConnectionResetError traceback (WinError 10054) from transport clean-up; skip
    those and pass everything else to asyncio's usual handler."""
    exc = context.get("exception")
    if isinstance(exc, _DISCONNECTS) or _late_bytes_after_close(exc):
        return
    loop.default_exception_handler(context)


def _late_bytes_after_close(exc: BaseException | None) -> bool:
    """A client sent bytes on a connection the server had already closed; uvicorn then tries to answer 400 on it and
    h11 refuses. Nobody is there to read that answer, so it is a disconnect, not an error. Only that exact case."""
    try:
        import h11
    except ImportError:
        return False
    return isinstance(exc, h11.LocalProtocolError) and "state=CLOSED" in str(exc)


def safe_mode() -> bool:
    """Started after two failed starts in a row (or with --safe): the core only, no background work or MCP servers."""
    return os.environ.get("ATLAS_SAFE") == "1"


async def idle_jobs(app: FastAPI, now: float | None = None) -> dict[str, Any] | None:
    """Once a day, when Atlas has been idle: the tidy-up, and once a week the self-checks (the weekly check-up).
    Returns what was done, or None when it was not time (or Atlas is stopped)."""
    from . import tidy

    now = time.time() if now is None else now
    marker = data_dir() / "tidy.json"
    try:
        last = json.loads(marker.read_text(encoding="utf-8")).get("at", 0) if marker.exists() else 0
    except (OSError, ValueError):
        last = 0
    if getattr(app.state, "stopped", lambda: False)() or not tidy.due(last, app.state.last_activity, now):
        return None
    done = await asyncio.to_thread(tidy.tidy, data_dir(), builtin.workspace(), now)
    bench = getattr(app.state, "bench", None)
    hist = bench.history() if bench is not None else []
    if bench is not None and (not hist or now - hist[-1].get("at", 0) >= 7 * 86400):
        run = await asyncio.to_thread(bench.run)
        if run["total"] and run["passed"] == run["total"] and getattr(app.state, "versions", None):
            app.state.versions.mark_good()
        done["weekly_check"] = f"{run['passed']} of {run['total']} self-checks passed"
        if run["regressions"] and getattr(app.state, "alert", None):
            app.state.alert("Weekly check-up: something that worked before does not now: " + ", ".join(run["regressions"]))
    write_private(marker, json.dumps({"at": now, "done": done}))
    app.state.audit("tidy.done", done or {"nothing": "to tidy"})
    return done


@asynccontextmanager
async def _lifespan(app: FastAPI):
    asyncio.get_running_loop().set_exception_handler(quiet_disconnects)
    if safe_mode():
        yield
        return
    guardian = getattr(app.state, "guardian", None)
    task = None
    if guardian is not None:
        async def later():
            await asyncio.sleep(20)  # let Atlas start first
            await guardian.loop()
        task = asyncio.get_running_loop().create_task(later())
    watches = getattr(app.state, "watches", None)
    wtask = None
    if watches is not None:
        async def watch_later():
            await asyncio.sleep(30)
            await watches.loop(paused=getattr(app.state, "stopped", lambda: False))
        wtask = asyncio.get_running_loop().create_task(watch_later())
    async def backups_daily():
        await asyncio.sleep(60)
        while True:
            try:
                await asyncio.to_thread(backup.daily_backup)
            except Exception:  # noqa: BLE001 - a failed backup must never stop Atlas
                pass
            await asyncio.sleep(6 * 3600)
    btask = asyncio.get_running_loop().create_task(backups_daily())
    app.state.loop = asyncio.get_running_loop()

    async def clipboard_watch():  # only while clipboard history is on (Windows)
        while True:
            await asyncio.sleep(1.5)
            clip = getattr(app.state, "clipboard", None)
            if clip is None or sys.platform != "win32":
                continue
            try:
                clip.poll()
            except Exception:  # noqa: BLE001
                pass
    ctask = asyncio.get_running_loop().create_task(clipboard_watch())

    async def telegram_watch():  # only while a Telegram bot is set up
        while True:
            tg = getattr(app.state, "telegram", None)
            handlers = getattr(app.state, "telegram_handlers", None)
            try:
                if tg is not None and handlers and tg.token() and not getattr(app.state, "offline", lambda: False)():
                    await tg.poll_once(*handlers)
                    continue
            except Exception:  # noqa: BLE001 - offline, or a bad token: try again later
                await asyncio.sleep(30)
                continue
            await asyncio.sleep(5)
    gtask = asyncio.get_running_loop().create_task(telegram_watch())

    async def inbox_watch():
        while True:
            await asyncio.sleep(60)
            try:
                if getattr(app.state, "inbox_check", None):
                    app.state.inbox_check()
            except Exception:  # noqa: BLE001
                pass
    itask = asyncio.get_running_loop().create_task(inbox_watch())

    async def tidy_when_idle():  # the overnight tidy-up: once a day, only when nobody is using Atlas
        while True:
            await asyncio.sleep(600)
            try:
                await idle_jobs(app)
            except Exception:  # noqa: BLE001 - housekeeping must never stop Atlas
                pass
    ttask = asyncio.get_running_loop().create_task(tidy_when_idle())
    phone = getattr(app.state, "phone", None)
    if phone is not None and getattr(app.state, "phone_wanted", lambda: False)():
        try:
            await phone.start()
        except Exception as exc:  # noqa: BLE001 - the phone is a bonus: Atlas runs without it
            print(f"Phone access did not start: {exc}", flush=True)
    yield
    if phone is not None:
        await phone.stop()
    btask.cancel()
    ttask.cancel()
    itask.cancel()
    ctask.cancel()
    gtask.cancel()
    for t in (task, wtask):
        if t:
            t.cancel()


def create_app(port: int = 8765) -> FastAPI:
    app = FastAPI(title="Atlas", version=__version__, docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=_lifespan)
    state: dict[str, Any] = {"settings": Settings.load()}
    registry = McpRegistry(data_dir() / "mcp_servers.json")
    app.state.last_activity = time.time()
    usage = Usage(data_dir() / "usage.json", lambda: state["settings"])
    install_usage(usage)  # every AI answer is counted, and brains over a limit are skipped
    app.state.usage = usage
    audit = Audit(data_dir() / "activity.log", lambda: state["settings"].secrets())
    app.state.audit = audit
    memory = Memory(data_dir() / "memory.json")
    tools = {**build_builtin_tools(memory), **({} if safe_mode() else build_mcp_tools(registry))}
    from .projects import build_project_tools, memory_prompt

    assistant = Assistant(lambda: state["settings"], tools, audit,
                          memory_prompt(memory.prompt, lambda: "" if state["settings"].guest else state["settings"].active_project),
                          data_dir() / "conversation.json")
    builtin.ACTIVE_PROJECT = lambda: state["settings"].active_project
    pictures = Pictures(data_dir() / "pictures.json", {"camera": data_dir() / "camera", "screen": data_dir() / "screenshots"})
    meaning = Meaning(data_dir() / "memory_vectors.json")
    assistant.related = lambda text: meaning.related(text, memory.for_ai())
    tools.update(build_computer_tools(assistant.look, pictures.add))
    tools.update(build_picture_tools(pictures))
    reminders = Reminders(data_dir() / "reminders.json")
    todos = Todos(data_dir() / "todos.json")

    missions_box: dict[str, Missions] = {}

    record = ToolRecord(data_dir() / "tool_record.json")
    assistant.record = record

    # Stop everything (the panic button): no tool runs, no mission starts, watching pauses, every waiting permission
    # is refused, until the user unlocks. Kept on disk, so a restart does not undo it.
    stop_flag = data_dir() / "stopped.json"
    state["stopped"] = stop_flag.exists()
    assistant.stopped = lambda: state["stopped"]
    app.state.stopped = lambda: state["stopped"]

    def plan_hints() -> str:
        bad = record.unreliable()
        return ("Tools that have been unreliable lately (prefer other ways): " + ", ".join(bad)) if bad else ""

    def spent_on(m: dict[str, Any]) -> int:  # the tokens a mission has used so far (its own task in usage)
        t = usage.task(f"mission {m['id']}: {m['objective'][:60]}")
        return int(t.get("in", 0)) + int(t.get("out", 0))

    def missions() -> Missions:  # created on first use, inside the running event loop
        if "m" not in missions_box:
            missions_box["m"] = Missions(data_dir() / "missions", assistant.ask_ai, assistant.work, audit, plan_hints,
                                         spent_on, lambda: settings().mission_budget)
        return missions_box["m"]

    async def briefing_extra() -> str:
        weather_line = ""
        if settings().home_place and not state["stopped"]:  # the home place in Settings is the consent to look it up
            try:
                from . import sources

                weather_line = "\n" + (await sources.weather(settings().home_place)).split("\n(")[0]
            except ToolError as exc:
                weather_line = f"\nWeather for {settings().home_place}: not available ({exc})"
        return await asyncio.to_thread(_briefing_rest) + weather_line

    def _briefing_rest() -> str:
        bad = [f"{f['check']}: {f['found']}" for f in diagnose() if f["level"] != "ok"]
        open_ = [f"{m['objective'][:80]} ({m['status']})" for m in missions().all()
                 if m["status"] in ("running", "planning", "interrupted", "stopped")]
        recent = [d["decision"][:100] for d in decisions.all()[-3:]]
        to_do = [t["text"][:80] for t in todos.open()[:8]]
        return (today_text(calendar) + "\nComputer health: " + ("; ".join(bad) if bad else "all checks fine.")
                + ("\nUnfinished missions: " + "; ".join(open_) if open_ else "")
                + ("\nRecent decisions: " + "; ".join(recent) if recent else "")
                + ("\nTo-do: " + "; ".join(to_do) if to_do else ""))

    async def start_mission(a):
        m = missions().start(str(a.get("objective", "")), mission_note(str(a.get("objective", ""))))
        return ToolResult(True, f"Mission {m['id']} started: it plans, works step by step (asking you before anything "
                          "sensitive), checks the result and writes a report. Follow it on the Missions page.", {"id": m["id"]})

    tools.update(build_productivity_tools(reminders, assistant.ask_ai, briefing_extra))
    tools.update(build_extra_tools(lambda: assistant.transcript))
    from .restore import before_big_change, build_restore_tools

    tools.update(build_software_tools(lambda what: before_big_change(what, data_dir(), state["settings"].restore_points)))
    tools.update(build_restore_tools(data_dir()))
    from . import uia as _uia

    _uia.MEMORY_FILE = data_dir() / "ui_memory.json"  # controls remembered by several clues, across restarts
    tools.update(build_uia_tools())
    tools.update(build_local_model_tools())
    tools.update(build_source_tools())
    tools.update(build_todo_tools(todos))
    tools.update(build_life_tools(data_dir(), assistant.ask_ai))
    tools.update(build_story_tools(Bible(data_dir() / "story.json")))
    tools.update(build_studio_tools(data_dir(), assistant.ask_ai))
    tools.update(build_notes_tools(assistant.ask_ai))
    tools.update(build_library_tools())
    tools.update(build_cover_tools())
    tools.update(build_home_tools(lambda: state["settings"]))
    tools.update(build_audio_tools())
    tools.update(build_stt_tools())
    tools.update(build_ebook_tools())
    tools.update(build_prepublish_tools())
    tools.update(build_ocr_tools())
    tools.update(build_mixing_tools())
    tools.update(build_appcard_tools())
    tools.update(build_dubbing_tools(assistant.ask_ai))
    tools.update(build_video_tools(assistant.look))
    tools.update(build_browser_tools(data_dir()))
    tools.update(build_appskill_tools())
    from .github import GitHub, build_github_tools
    from .openapi import Apis, build_openapi_tools
    from .hops import build_hop_tools
    from .scan import build_scan_tools
    from .plugins import Plugins, register as register_plugins
    from .shapes import apply as apply_shapes

    plugins = Plugins(data_dir())
    for problem in register_plugins(plugins, tools):
        print(f"Plugin not loaded: {problem}", flush=True)

    @app.get("/api/plugins")
    async def plugins_list() -> dict[str, Any]:
        return {"folder": str(plugins.folder), "plugins": plugins.all()}

    @app.post("/api/plugins/{name}/{action}")
    async def plugins_act(name: str, action: str) -> dict[str, Any]:
        """Only from the window: the AI has no tool for this, and cannot write to the plugins folder."""
        try:
            if action == "approve":
                plugins.approve(name)
            elif action == "off":
                plugins.turn_off(name)
            else:
                raise HTTPException(404, "Unknown action.")
        except ToolError as exc:
            raise HTTPException(400, str(exc))
        problems = register_plugins(plugins, tools)
        audit("plugin." + action, {"name": name})
        return {"plugins": plugins.all(), "problems": problems}

    tools.update(build_scan_tools(assistant.look, lambda args: tools["spend_add"].run(args)))

    tools.update(build_hop_tools(assistant.ask_ai))

    def set_api_key(name: str, key: str) -> None:
        s = settings()
        s.api_keys = {**(s.api_keys or {}), name: key} if key else {k: v for k, v in (s.api_keys or {}).items() if k != name}
        save(s)

    tools.update(build_openapi_tools(Apis(data_dir() / "apis.json"), tools, lambda: state["settings"].api_keys or {},
                                     set_api_key))

    tools.update(build_github_tools(GitHub(lambda: state["settings"].github_token)))
    tools.update(build_project_tools(lambda: state["settings"], lambda s: save(s), memory))
    tools.update(build_vault_tools(lambda: state["settings"].notes_folder))
    tools.update(build_analyst_tools(memory, assistant.ask_ai))

    async def call_history(a):  # the calls Atlas started, newest first, from its own activity log
        runs = [r for r in audit.tail(5000) if r["action"] in ("tool.run", "approval.denied")
                and (r["detail"].get("tool") == "call_start")]
        lines = []
        for r in runs[:20]:
            who = (r["detail"].get("arguments") or {})
            target = who.get("contact") or who.get("number") or "?"
            when = time.strftime("%a %d %b %H:%M", time.localtime(r["at"]))
            lines.append(f"- {when}: {target}" + (" (you did not allow it)" if r["action"] == "approval.denied" else ""))
        return ToolResult(True, "\n".join(lines) or "No calls yet.")

    tools["call_history"] = Tool("call_history", "The phone calls Atlas started (or was asked to), newest first.",
                                 _obj({}, []), lambda a: Risk.READ, call_history)
    clip = ClipboardHistory(lambda: bool(state["settings"].clipboard_history) and not state["settings"].guest)
    app.state.clipboard = clip
    tools.update(build_clipboard_tools(clip))
    alerts: list[dict[str, Any]] = []

    def alert(msg: str, kind: str = "safety") -> None:
        shown = kind != "health" or health_alert_shown(settings().proactivity)  # quiet: health alerts are only logged
        if shown:
            alerts.append({"at": time.time(), "text": msg})
        audit("guardian.alert", {"text": msg, "kind": kind, **({} if shown else {"shown": False})})

    app.state.guardian = Guardian(lambda msg: alert(msg, "health"))
    app.state.alert = alert
    decisions = Decisions(data_dir() / "decisions.json")
    contacts = Contacts(data_dir() / "contacts.json")
    calendar = Calendar(data_dir() / "calendar.json")
    tools.update(build_daily_tools(calendar, lambda: settings(), contacts))
    workflows = Workflows(data_dir() / "workflows.json")
    from .episodes import build_episode_tools
    from .skills import build_skill_tools

    tools.update(build_episode_tools(data_dir, lambda: audit.tail(20000), lambda: assistant.transcript))

    from .inbox import build_inbox_tools

    tools.update(build_inbox_tools(lambda: settings(), assistant.ask_ai))
    from .watchme import WatchMe, build_watch_me_tools

    tools.update(build_watch_me_tools(WatchMe(), lambda name, objective, steps: workflows.save(name, objective, steps)))
    tools.update(build_skill_tools(workflows, assistant.ask_ai, lambda: list(reversed(audit.tail(2000)))))
    triggers = Triggers(data_dir() / "triggers.json")
    tools.update(build_trigger_tools(triggers, lambda: [w["name"] for w in workflows.all()]))
    trigger_missions: set[str] = set()

    def fire(t: dict[str, Any], what: str) -> None:
        try:
            w = workflows.get(t["workflow"])
        except ToolError:
            audit("trigger.failed", {"id": t["id"], "why": f"the workflow {t['workflow']!r} is gone"})
            return
        m = missions().start(workflows.objective_for(w, f"What happened: {what[:500]}"),
                             note=f"Started by trigger {t['id']} (when {t['event']}).")
        trigger_missions.add(m["id"])
        audit("trigger.fired", {"id": t["id"], "event": t["event"], "workflow": w["name"], "mission": m["id"]})

    def on_event(action: str, detail: dict[str, Any]) -> None:
        if state["stopped"] or safe_mode():
            return
        ev = event_of(action, detail)
        if ev is None or (ev[0] == "mission" and detail.get("id") in trigger_missions):
            return  # a mission a trigger started never sets off another: no chains, no loops
        for t in triggers.matching(*ev):
            loop = getattr(app.state, "loop", None)
            try:
                asyncio.get_running_loop()
                fire(t, ev[1])
            except RuntimeError:  # from a worker thread: hand it to Atlas's own loop
                if loop is not None:
                    loop.call_soon_threadsafe(fire, t, ev[1])

    audit.listeners.append(on_event)

    def inbox_check() -> list[str]:
        new = triggers.new_inbox_files(builtin.workspace() / "Inbox")
        for name in new:
            on_event("inbox.arrived", {"name": name})
        return new

    app.state.inbox_check = inbox_check
    bench = Benchmark(data_dir() / "benchmark.json")
    app.state.bench = bench
    def improve() -> list[dict[str, str]]:
        return proposals(record, bench.history(), missions().all(), diagnose(), workflows.all())

    tools.update(build_knowledge_tools(memory, decisions, contacts, workflows, record, lambda: assistant.transcript,
                                       lambda objective: missions().start(objective), bench, improve))
    watches = Watches(data_dir() / "watches.json", lambda msg: alert(msg, "watch"))
    app.state.watches = watches
    tools.update(build_watch_tools(watches))
    tools["mission_start"] = Tool("mission_start", "Start a mission for a large, multi-step objective the user wants "
                                  "handled end to end (it runs in the background and reports back).",
                                  _obj({"objective": {"type": "string"}}, ["objective"]), lambda a: Risk.READ, start_mission)
    app.state.assistant, app.state.registry = assistant, registry
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").lower()
        if host not in allowed_hosts:
            return JSONResponse({"detail": "Atlas only answers on this computer."}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-atlas-client") != "1":
            return JSONResponse({"detail": "Missing x-atlas-client header."}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            app.state.last_activity = time.time()  # the user (or the window) did something: not idle
        resp: Response = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = ("camera=(self), microphone=(self), geolocation=(), payment=(), usb=(), "
                                              "serial=(), hid=(), bluetooth=()")
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def settings() -> Settings:
        return state["settings"]

    def save(s: Settings) -> dict[str, Any]:
        s.save()
        state["settings"] = s
        return s.public()

    from .versions import WATCHED, Versions

    versions = Versions(data_dir())
    app.state.versions = versions
    versions.snapshot("Atlas started")
    audit.listeners.append(lambda action, detail: versions.snapshot(action) if action.startswith(WATCHED) else None)

    from .desk import TAKEOVER, Presence, build_desk_tools
    from .local_models import running as ollama_running

    presence = Presence()
    tools.update(build_desk_tools(presence, TAKEOVER, ollama_running,
                                  lambda text: memory.add(text, category="lesson", source="you took over")))

    @app.get("/api/presence")
    async def presence_state() -> dict[str, Any]:
        """At the desk or away (keyboard and mouse idle time; no camera): the window holds spoken reminders while away."""
        return presence.state()

    from .local_models import create_from_gguf
    from .machines import build_machine_tools

    tools.update(build_machine_tools(data_dir(), calendar, create_from_gguf))

    from . import speechrec

    voices = speechrec.SpeechRecordings(data_dir() / "speech")

    @app.get("/api/speech")
    async def speech_overview() -> dict[str, Any]:
        """Caribbean voice recordings, with consent. Window only: the AI has no tool for these recordings."""
        return {"consent": speechrec.CONSENT_TEXT, "varieties": speechrec.VARIETIES, "ages": speechrec.AGES,
                "prompts": speechrec.PROMPTS, "speakers": voices.speakers(), "folder": str(voices.folder)}

    @app.post("/api/speech/speakers")
    async def speech_consent(body: ConsentBody) -> dict[str, Any]:
        try:
            sp = voices.consent(body.signature, body.label, body.variety, body.place, body.age, body.agree, body.share,
                                body.guardian)
        except ToolError as exc:
            raise HTTPException(400, str(exc))
        audit("speech.consent", {"speaker": sp["id"], "share": sp["share"]})
        return sp

    @app.get("/api/speech/speakers/{sid}")
    async def speech_speaker(sid: str) -> dict[str, Any]:
        try:
            return voices.detail(sid)
        except KeyError:
            raise HTTPException(404, "No such speaker.")

    @app.post("/api/speech/speakers/{sid}/recordings")
    async def speech_record(sid: str, body: RecordingBody) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(voices.record, sid, body.prompt, body.mime, body.data, body.said, body.seconds)
        except KeyError:
            raise HTTPException(404, "No such speaker.")
        except ToolError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/speech/speakers/{sid}/recordings/{pid}")
    async def speech_audio(sid: str, pid: str) -> Response:
        try:
            p = voices.audio(sid, pid)
        except KeyError:
            raise HTTPException(404, "No such recording.")
        return FileResponse(p)

    @app.post("/api/speech/speakers/{sid}/delete")
    async def speech_delete(sid: str) -> dict[str, Any]:
        try:
            voices.delete(sid)
        except KeyError:
            raise HTTPException(404, "No such speaker.")
        audit("speech.deleted", {"speaker": sid})
        return {"speakers": voices.speakers()}

    @app.get("/api/speech/export")
    async def speech_export() -> Response:
        data, n = await asyncio.to_thread(voices.export)
        audit("speech.exported", {"speakers": n})
        return Response(data, media_type="application/zip",
                        headers={"content-disposition": 'attachment; filename="caribbean-voices.zip"'})

    from .phone import PhoneAccess

    def phone_shot() -> dict[str, Any]:
        from .computer import screenshot

        return screenshot()

    phone = PhoneAccess(data_dir(), assistant, audit, phone_shot, lambda: int(settings().phone_port or 8766))
    app.state.phone, app.state.phone_wanted = phone, lambda: bool(settings().phone_access)

    @app.get("/api/phone")
    async def phone_status() -> dict[str, Any]:
        return phone.status()

    @app.post("/api/phone")
    async def phone_switch(body: PhoneBody) -> dict[str, Any]:
        """Only from this computer's own window: turning phone access on, pairing and device rights are never AI tools."""
        s = settings()
        if body.port:
            if phone.server and body.port != s.phone_port:
                await phone.stop()
            s.phone_port = body.port
        s.phone_access = body.on
        save(s)
        try:
            st = await (phone.start() if body.on else phone.stop())
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(500, f"Phone access did not start: {exc}")
        audit("phone.settings", {"on": body.on, "port": s.phone_port})
        return st

    @app.post("/api/phone/pair")
    async def phone_pair() -> dict[str, Any]:
        if not phone.server:
            raise HTTPException(400, "Turn phone access on first.")
        code = phone.devices.new_code()
        out = phone.status()
        url = (phone.urls() or [{"url": ""}])[0]["url"]
        if url:
            import segno

            out["qr"] = segno.make(f"{url}#pair={code['code']}", error="m").svg_inline(scale=5, dark="#0b1020", light="#ffffff")
            out["pair_url"] = url
        return out

    @app.post("/api/phone/devices/{did}/{action}")
    async def phone_device(did: str, action: str, body: DeviceBody) -> dict[str, Any]:
        try:
            if action == "remove":
                phone.devices.remove(did)
            elif action == "rights":
                phone.devices.update(did, can_approve=body.can_approve, can_view_screen=body.can_view_screen)
            else:
                raise HTTPException(404, "Unknown action.")
        except KeyError:
            raise HTTPException(404, "No such device.")
        audit("device." + action, {"id": did, **body.model_dump(exclude_none=True)})
        return phone.status()

    @app.get("/api/phone/ca.crt")
    async def phone_ca() -> Response:
        p = data_dir() / "tls" / "ca.crt"
        if not p.exists():
            raise HTTPException(404, "Turn phone access on first: that makes the certificate.")
        return FileResponse(p, media_type="application/x-x509-ca-cert", filename="atlas-ca.crt")

    async def to_phone(args: dict[str, Any]) -> ToolResult:
        src = builtin.inside(str(args.get("path", "")))
        if not src.is_file():
            raise ToolError(f"There is no file {args.get('path')} in Atlas's folder.")
        dest = builtin.inside("To phone") / src.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        return ToolResult(True, f"{src.name} is ready on your phone: open Atlas there and look under Files."
                          + ("" if phone.server else " (Phone access is off: turn it on in Settings.)"))

    tools["send_to_phone"] = Tool("send_to_phone", "Put a file from Atlas's folder where the user's paired phone can "
                                  "download it.", _obj({"path": {"type": "string"}}, ["path"]),
                                  lambda a: Risk.PERSONAL, to_phone)

    from . import prompts as prompt_store
    from .tuning import Tuner

    prompt_store.STATE["folder"] = data_dir() / "prompts"
    tuner = Tuner(lambda: settings(), tools, assistant.ask_ai, audit)

    @app.get("/api/prompts")
    async def prompts_list() -> dict[str, Any]:
        """Atlas's tunable instructions, any version waiting for approval, and the last tuning run. Window only: the AI
        has no tool to change its own instructions."""
        return {"prompts": prompt_store.listing(), "running": tuner.state["running"], "last": tuner.state["last"]}

    @app.post("/api/prompts/{name}/{action}")
    async def prompts_act(name: str, action: str) -> dict[str, Any]:
        if name not in prompt_store.REGISTRY:
            raise HTTPException(404, "No instruction with that name.")
        try:
            if action == "tune":
                tuner.start(name)
            elif action == "approve":
                waiting = prompt_store.proposals().get(name)
                if not waiting:
                    raise HTTPException(400, "Nothing is waiting for approval.")
                prompt_store.approve(name, waiting["text"])
                prompt_store.drop_proposal(name)
            elif action == "reject":
                prompt_store.drop_proposal(name)
            elif action == "reset":
                prompt_store.reset(name)
            else:
                raise HTTPException(404, "Unknown action.")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        audit("prompts." + action, {"name": name})
        return await prompts_list()

    @app.get("/api/versions")
    async def versions_list() -> list[dict[str, Any]]:
        return [{k: v[k] for k in ("n", "at", "reason", "good")} for v in versions.all()]

    @app.post("/api/versions/restore")
    async def versions_restore(body: dict[str, Any]) -> dict[str, Any]:
        n = body.get("n")
        try:
            v = await asyncio.to_thread(versions.restore, int(n) if n is not None else None)
        except (ToolError, ValueError) as exc:
            raise HTTPException(400, str(exc))
        state["settings"] = Settings.load()
        audit("versions.restored", {"to": v["n"]})
        return {"restored": v["n"], "note": f"Went back to version {v['n']} ({v['reason']}). What was there is kept "
                "as a version too. Restart Atlas to use everything."}

    def mcp_view() -> dict[str, Any]:
        try:
            found = registry.servers()
        except McpError as exc:
            raise HTTPException(500, str(exc))
        return {"servers": [c.public() | {"last_error": registry.last_error.get(n)} for n, c in found.items()],
                "file": str(registry.path)}

    # ------------------------------------------------------------------ basics
    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        s = settings()
        return {"ok": True, "app": "atlas", "version": __version__, "assistant_name": s.assistant_name,
                "ready": bool(s.active_provider()), "pending_approvals": len(assistant.pending()),
                "stopped": state["stopped"], "safe_mode": safe_mode()}

    @app.post("/api/quit")
    async def quit_() -> dict[str, Any]:
        server = getattr(app.state, "server", None)
        if server is not None:
            server.should_exit = True
        return {"ok": True}

    # ------------------------------------------------------------------ settings
    @app.get("/api/settings")
    async def get_settings() -> dict[str, Any]:
        return settings().public() | {"talk_styles": [{"id": k, **v} for k, v in talkstyle.STYLES.items()]}

    @app.post("/api/settings")
    async def set_settings(body: SettingsBody) -> dict[str, Any]:
        s = Settings.load()
        s.keys = settings().keys
        was_private = s.private_chat
        for k, v in body.model_dump(exclude_none=True).items():
            if k == "provider" and v and v not in PROVIDERS:
                raise HTTPException(400, "Unknown AI provider.")
            if k == "notes_folder" and v.strip():
                try:
                    v = str(check_folder(v.strip()))
                except ToolError as exc:
                    raise HTTPException(400, str(exc))
            setattr(s, k, v.strip() if isinstance(v, str) else v)
        if body.private_chat is True and not was_private:  # a private conversation starts fresh, and leaves no trace
            assistant.reset()
            (data_dir() / "conversation.json").unlink(missing_ok=True)
        if body.private_chat is False and was_private:
            assistant.history, assistant.history_provider, assistant.transcript = [], None, []
        audit("settings.changed", body.model_dump(exclude_none=True))
        return save(s)

    @app.post("/api/home")
    async def home_setup(body: HomeBody) -> dict[str, Any]:
        """Home Assistant: its address and access token (kept protected, never shown again)."""
        s = settings()
        s.home_url = body.url.rstrip("/")
        if body.token is not None:
            s.home_token = body.token
        audit("home.setup", {"url": s.home_url, "token": "saved" if s.home_token else "none"})
        return save(s)

    # ------------------------------------------------------------------ Telegram
    telegram = Telegram(data_dir() / "telegram.json", lambda: settings().telegram_token)
    app.state.telegram = telegram
    app.state.offline = lambda: settings().offline

    def phone_decide(text: str) -> str | None:
        """From the phone: "no" refuses a waiting request; "yes" allows only a lookup."""
        waiting = assistant.pending()
        t = text.strip().lower().rstrip(".!")
        if len(waiting) != 1 or t not in ("yes", "y", "ok", "allow", "no", "n", "don't", "deny", "stop"):
            return None
        a = waiting[0]
        if t in ("no", "n", "don't", "deny", "stop"):
            assistant.decide(a["id"], False)
            return f"Refused: {a['explain']}"
        if a.get("trustable"):
            assistant.decide(a["id"], True)
            return f"Allowed: {a['explain']}"
        return f"That one needs your OK on the computer: {a['explain']}"

    async def phone_chat(text: str) -> str:
        audit("telegram.message", {"length": len(text)})
        told: set[str] = set()

        async def tell_about_permissions():
            while True:
                await asyncio.sleep(1.0)
                for a in assistant.pending():
                    if a["id"] not in told:
                        told.add(a["id"])
                        how = "Reply yes or no." if a.get("trustable") else "Reply no to refuse, or approve it on the computer."
                        try:
                            await telegram.send(telegram.paired(), f"Atlas wants to: {a['explain']} {how}")
                        except Exception:  # noqa: BLE001
                            pass
        watcher = asyncio.get_running_loop().create_task(tell_about_permissions())
        try:
            r = await chat(ChatBody(text=text))
            return r["answer"]
        except HTTPException as exc:
            return f"Atlas could not answer: {exc.detail}"
        finally:
            watcher.cancel()

    app.state.telegram_handlers = (phone_chat, phone_decide)

    @app.post("/api/github")
    async def github_setup(body: dict[str, Any]) -> dict[str, Any]:
        """The GitHub token (kept protected, never shown again); an empty one removes it."""
        tok = str(body.get("token") or "").strip()
        if tok and not re.fullmatch(r"(github_pat_|ghp_)[A-Za-z0-9_]{20,250}", tok):
            raise HTTPException(400, "That does not look like a GitHub token (they start with github_pat_).")
        s = settings()
        s.github_token = tok
        save(s)
        audit("github.setup", {"token": "saved" if tok else "removed"})
        return {"set": bool(tok)}

    @app.get("/api/telegram")
    async def telegram_view() -> dict[str, Any]:
        s = settings()
        paired = telegram.paired()
        return {"set": bool(s.telegram_token), "paired": paired is not None,
                "code": telegram.pairing_code() if s.telegram_token and paired is None else ""}

    @app.post("/api/telegram")
    async def telegram_setup(body: TelegramBody) -> dict[str, Any]:
        s = settings()
        s.telegram_token = body.token
        if not body.token:
            telegram.unpair()
        save(s)
        audit("telegram.setup", {"token": "saved" if body.token else "removed"})
        return await telegram_view()

    @app.delete("/api/telegram/pairing")
    async def telegram_unpair() -> dict[str, Any]:
        telegram.unpair()
        audit("telegram.unpaired", {})
        return await telegram_view()

    # ------------------------------------------------------------------ the writing room
    def writing_dir() -> Path:
        d = builtin.workspace() / "Studio" / "Writing"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def writing_file(name: str) -> Path:
        n = name.strip().removesuffix(".md").strip()
        if not n or n.startswith("."):
            raise HTTPException(400, "That name is not allowed.")
        return writing_dir() / f"{n}.md"

    @app.get("/api/write")
    async def write_list() -> list[dict[str, Any]]:
        return [{"name": f.stem, "words": len(f.read_text(encoding="utf-8", errors="replace").split()),
                 "changed": f.stat().st_mtime}
                for f in sorted(writing_dir().glob("*.md"), key=lambda f: -f.stat().st_mtime)]

    @app.get("/api/write/{name}")
    async def write_read(name: str) -> dict[str, Any]:
        f = writing_file(name)
        if not f.exists():
            raise HTTPException(404, "No such piece.")
        return {"name": f.stem, "text": f.read_text(encoding="utf-8", errors="replace")}

    @app.put("/api/write")
    async def write_save(body: WriteBody) -> dict[str, Any]:
        """The user's own typing in the writing room (saved as they write; the earlier version is kept for undo)."""
        f = writing_file(body.name)
        if f.exists() and f.read_text(encoding="utf-8", errors="replace") == body.text:
            return {"name": f.stem, "saved": False, "words": len(body.text.split())}
        builtin.before_write(f)
        f.write_text(body.text, encoding="utf-8")
        return {"name": f.stem, "saved": True, "words": len(body.text.split())}

    @app.post("/api/write/help")
    async def write_help(body: WriteHelpBody) -> dict[str, Any]:
        """Continue the piece (in the user's learnt style, if any) or critique it; nothing is saved by this."""
        if len(body.text.split()) < 5:
            raise HTTPException(400, "Write a few lines first.")
        from .security import wrap_untrusted
        from .studio import CRITIC_KINDS, style_text

        try:
            style = json.loads((data_dir() / "style.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            style = None
        piece = wrap_untrusted("the user's draft", body.text[-30000:]).render()
        try:
            if body.kind == "continue":
                out = await assistant.ask_ai(
                    "Continue the user's draft with the next one or two paragraphs, in the same voice, tense and "
                    "point of view. Write only the new text, nothing about it." + (" Their style, measured from their "
                    "writing: " + style_text(style) if style else ""), piece)
            else:
                out = await assistant.ask_ai(
                    "You are an honest, experienced editor; do not flatter. Judge: " + CRITIC_KINDS["story"] + ". Give "
                    "'## What works', '## What does not work yet' (with short quotes) and '## Next draft' (3 changes).", piece)
        except LLMError as exc:
            raise HTTPException(502, assistant.redact(str(exc)))
        except Exception as exc:  # noqa: BLE001 - words, not a bare error number
            audit("write.error", {"error": f"{type(exc).__name__}: {exc}"})
            raise HTTPException(500, assistant.redact(f"Atlas could not help with the piece ({type(exc).__name__}). "
                                                      "Your writing is saved and unchanged."))
        return {"kind": body.kind, "text": out.strip()}

    @app.get("/api/cloud")
    async def cloud_view() -> dict[str, Any]:
        return {"current": str(workspace()), "folders": builtin.cloud_folders(),
                "chosen": (data_dir() / "workspace.txt").read_text(encoding="utf-8").strip()
                if (data_dir() / "workspace.txt").exists() else ""}

    @app.post("/api/cloud")
    async def cloud_choose(body: CloudBody) -> dict[str, Any]:
        """Keep Atlas's folder in a cloud folder (it then syncs), or back in the usual place. Files are copied, not
        moved: nothing is deleted from where they were."""
        import shutil

        if os.environ.get("ATLAS_WORKSPACE"):
            raise HTTPException(400, "Atlas's folder is set by ATLAS_WORKSPACE on this computer.")
        allowed = {f["path"]: f["name"] for f in builtin.cloud_folders()}
        if body.path and body.path not in allowed:
            raise HTTPException(400, "Choose one of the cloud folders Atlas found.")
        old = workspace()
        target = Path(body.path) / "Atlas" if body.path else None
        copied = 0
        if target is not None:
            target.mkdir(parents=True, exist_ok=True)
            for f in old.rglob("*"):
                dest = target / f.relative_to(old)
                if f.is_file() and not dest.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dest)
                    copied += 1
            write_private(data_dir() / "workspace.txt", str(target))
        else:
            (data_dir() / "workspace.txt").unlink(missing_ok=True)
        audit("cloud.folder", {"to": str(target or "the usual place"), "copied": copied})
        return {**(await cloud_view()), "copied": copied, "from": str(old)}

    @app.post("/api/brains/test")
    async def brain_trial(body: TrialBody) -> dict[str, Any]:
        """Try a brain before switching to it (three short checks)."""
        try:
            r = await brains.trial(settings(), body.provider, body.model)
        except LLMError as exc:
            raise HTTPException(400, str(exc))
        audit("brain.tested", {"provider": body.provider, "model": r["model"], "passed": r["passed"]})
        return r

    @app.post("/api/keys")
    async def set_key(body: KeyBody) -> dict[str, Any]:
        if body.provider not in PROVIDERS:
            raise HTTPException(400, "Unknown AI provider.")
        s = settings()
        if body.key:
            s.keys[body.provider] = body.key  # the brain choice (Automatic or a chosen one) is left as it is
        else:
            s.keys.pop(body.provider, None)
        audit("key.saved" if body.key else "key.removed", {"provider": body.provider})
        return save(s)

    # ------------------------------------------------------------------ chat
    @app.post("/api/chat")
    async def chat(body: ChatBody) -> dict[str, Any]:
        return await answer(body)

    @app.post("/api/chat/stream")
    async def chat_stream(body: ChatBody):
        """The same answer as /api/chat, but the window sees it begin at once: a start event straight away, each
        tool as it starts, the AI's text as it arrives, then the finished answer (which replaces the preview)."""
        from fastapi.responses import StreamingResponse

        from . import llm as _llm

        q: asyncio.Queue = asyncio.Queue()

        def emit(text: str) -> None:
            q.put_nowait({"type": "delta", "text": text})

        def on_tool(action: str, detail: dict[str, Any]) -> None:  # only this chat's tools, not a mission's
            if action == "tool.run" and _llm.STREAM.get() is emit:
                q.put_nowait({"type": "tool", "tool": detail.get("tool", "")})

        async def run() -> None:
            _llm.STREAM.set(emit)
            audit.listeners.append(on_tool)
            try:
                q.put_nowait({"type": "done", "result": await answer(body)})
            except HTTPException as exc:
                q.put_nowait({"type": "error", "status": exc.status_code, "detail": exc.detail})
            finally:
                if on_tool in audit.listeners:
                    audit.listeners.remove(on_tool)

        async def events():
            s = settings()
            first = brains.route(s, body.text) if not (body.council or body.debate) else None
            yield "data: " + json.dumps({"type": "start", "brain": brains.label(first) if first else ""}) + "\n\n"
            task = asyncio.get_running_loop().create_task(run())
            while True:
                ev = await q.get()
                yield "data: " + json.dumps(ev, default=str) + "\n\n"
                if ev["type"] in ("done", "error"):
                    break
            await task

        return StreamingResponse(events(), media_type="text/event-stream", headers={"cache-control": "no-store"})

    async def answer(body: ChatBody) -> dict[str, Any]:
        from .instant import command

        quick = None if (body.council or body.debate) else command(body.text)
        if quick:  # an instant command: done at once, no AI asked (no delay, works offline)
            if quick["kind"] == "stop":
                await stop_everything()
            elif quick["kind"] == "reset":
                assistant.reset()
            else:
                assistant.note_exchange(body.text, quick["answer"])
            audit("instant.command", {"kind": quick["kind"]})
            brain = {"provider": "atlas", "label": "Atlas (instant, no AI)", "model": "", "checked": False}
            return {"answer": quick["answer"], "tools": [], "provider": "atlas", "model": "", "brain": brain,
                    "next": [], "instant": quick["kind"], **({"page": quick["page"]} if "page" in quick else {})}
        try:
            return await assistant.chat(body.text, council=body.council, debate=body.debate)
        except LLMError as exc:
            raise HTTPException(502, assistant.redact(str(exc)))
        except Exception as exc:  # noqa: BLE001 - a bug must reach the user as words and the log as details
            import traceback

            print(assistant.redact(traceback.format_exc()), flush=True)
            audit("chat.error", {"error": f"{type(exc).__name__}: {exc}"})
            raise HTTPException(500, assistant.redact(
                f"Something went wrong inside Atlas ({type(exc).__name__}: {exc}). The details are in atlas.log "
                f"in {data_dir()}; your conversation is unchanged, so you can try again."))

    @app.get("/api/chat")
    async def transcript() -> dict[str, Any]:
        return {"messages": assistant.transcript}

    @app.post("/api/chat/reset")
    async def reset() -> dict[str, Any]:
        assistant.reset()
        return {"ok": True}

    @app.get("/api/approvals")
    async def approvals() -> list[dict[str, Any]]:
        return assistant.pending()

    # The trust ladder: how often each lookup was allowed or refused. After LADDER yeses and no no, Atlas offers
    # (on Home) to stop asking about it; only the user can say yes, here or in Settings.
    trust_file = data_dir() / "trust.json"

    def trust_counts() -> dict[str, dict[str, int]]:
        try:
            d = json.loads(trust_file.read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def count_decision(tool: str, allow: bool) -> None:
        if tool not in TRUSTABLE:
            return
        d = trust_counts()
        c = d.setdefault(tool, {"allowed": 0, "denied": 0})
        c["allowed" if allow else "denied"] += 1
        write_private(trust_file, json.dumps(d, indent=1))

    assistant.on_decision = count_decision

    def ladder_offers() -> list[dict[str, str]]:
        trusted = set(settings().trusted_lookups)
        return [{"kind": "trust", "tool": t,
                 "text": f"You have allowed \"{TRUSTABLE[t]}\" {c['allowed']} times and never refused it. Atlas can "
                         "stop asking about it (it only reads public information).", "ask": ""}
                for t, c in trust_counts().items()
                if t in TRUSTABLE and t not in trusted and c.get("allowed", 0) >= LADDER and not c.get("denied")]

    @app.get("/api/trust")
    async def trust_view() -> dict[str, Any]:
        counts = trust_counts()
        trusted = set(settings().trusted_lookups)
        return {"lookups": [{"tool": t, "label": label, "trusted": t in trusted, **counts.get(t, {"allowed": 0, "denied": 0})}
                            for t, label in TRUSTABLE.items()], "offers": ladder_offers()}

    @app.post("/api/trust")
    async def trust_set(body: TrustBody) -> dict[str, Any]:
        if body.tool not in TRUSTABLE:
            raise HTTPException(400, "Only lookups that read public information can run without asking.")
        s = settings()
        s.trusted_lookups = sorted((set(s.trusted_lookups) | {body.tool}) if body.trusted
                                   else (set(s.trusted_lookups) - {body.tool}))
        audit("trust.changed", {"tool": body.tool, "trusted": body.trusted})
        save(s)
        return await trust_view()

    @app.post("/api/approvals/{approval_id}")
    async def decide(approval_id: str, body: DecideBody) -> dict[str, Any]:
        if not assistant.decide(approval_id, body.allow):
            raise HTTPException(404, "That request is no longer waiting.")
        return {"ok": True}

    @app.get("/api/system")
    async def system() -> dict[str, Any]:
        return system_status()

    @app.get("/api/system/diagnose")
    async def system_diag() -> list[dict[str, str]]:
        return diagnose()

    @app.get("/api/reminders")
    async def reminders_list() -> list[dict[str, Any]]:
        return [r | {"when": when_text(r["due"])} for r in reminders.upcoming()]

    @app.get("/api/reminders/due")
    async def reminders_due() -> list[dict[str, Any]]:
        if quiet_now(settings()):  # quiet hours: they wait, and come when the quiet hours end
            return []
        due = reminders.due()
        for r in due:
            audit("reminder.due", {"text": r["text"]})
        return [r | {"when": when_text(r["due"])} for r in due]

    @app.get("/api/away")
    async def while_away(since: float = 0) -> list[dict[str, Any]]:
        """While you were away: what happened since you last looked, from Atlas's own activity log (facts, not a
        summary by the AI)."""
        out = []
        for e in reversed(audit.tail(2000)):  # oldest first
            if e.get("at", 0) <= since:
                continue
            d, a = e.get("detail") or {}, e.get("action")
            if a == "mission.finished":
                try:
                    goal = missions().get(d.get("id", ""))["objective"][:120]
                except KeyError:
                    goal = "a mission"
                out.append({"at": e["at"], "kind": "mission", "text": f"Mission {d.get('status', 'ended')}: {goal}"})
            elif a == "guardian.alert":
                out.append({"at": e["at"], "kind": "alert", "text": str(d.get("text", ""))[:300]})
            elif a == "reminder.due":
                out.append({"at": e["at"], "kind": "reminder", "text": f"Reminder: {str(d.get('text', ''))[:200]}"})
            elif a == "stop.everything":
                out.append({"at": e["at"], "kind": "stop", "text": "Stop everything was pressed."})
        return out[-30:]

    @app.post("/api/reminders/{rid}/done")
    async def reminder_done(rid: str) -> dict[str, Any]:
        if not reminders.done(rid):
            raise HTTPException(404, "No such reminder.")
        return {"ok": True}

    @app.get("/api/missions")
    async def missions_list() -> list[dict[str, Any]]:
        return [{k: m[k] for k in ("id", "objective", "status", "created", "updated")} | {
            "done": sum(1 for s in m["steps"] if s["status"] == "done"), "total": len(m["steps"]),
            "parent": m.get("parent", ""), "children": m.get("children", [])} for m in missions().all()]

    @app.get("/api/agents")
    async def agents_now() -> list[dict[str, Any]]:
        """Who is doing what: every mission at work, its current step, which specialist and brain, and its budget."""
        out = []
        s = settings()
        for m in missions().all():
            if m["status"] not in ("planning", "running", "verifying"):
                continue
            st = next((x for x in m["steps"] if x["status"] == "running"), None)
            role = (st or {}).get("role", "")
            brain = (s.role_brains or {}).get(role) or brains.route(s, "plan " + m["objective"]) or ""
            used = spent_on(m)
            out.append({"id": m["id"], "objective": m["objective"], "status": m["status"],
                        "step": (st or {}).get("title", "Planning" if m["status"] == "planning" else "Checking the result"),
                        "role": role or ("planner" if m["status"] == "planning" else "checker"),
                        "brain": brains.label(brain) if brain else "",
                        "done": sum(1 for x in m["steps"] if x["status"] == "done"), "total": len(m["steps"]),
                        "used": used, "budget": m.get("budget") or 0,
                        "left": max(0, (m.get("budget") or 0) - used) if m.get("budget") else None})
        return out

    def mission_note(objective: str) -> str:
        brain = brains.route(settings(), "plan " + objective)
        if brain in brains.SMALL_CONTEXT:  # measured: a small local model finishes few missions
            return ("Note: the only brain for this mission is the local AI. Small local models often fail multi-step "
                    "missions; for important ones add a stronger brain (Claude or OpenAI) in Settings.")
        return ""

    # ------------------------------------------------------------------ to-dos, backups, moving to a new computer
    # ------------------------------------------------------------------ thumbs up or down on answers
    feedback = Store(data_dir() / "feedback.json")

    @app.post("/api/feedback")
    async def feedback_add(body: FeedbackBody) -> dict[str, Any]:
        feedback.add({"good": body.good, "answer": body.answer[:2000], "question": body.question[:2000], "note": body.note})
        return await feedback_summary()

    @app.get("/api/feedback")
    async def feedback_summary() -> dict[str, Any]:
        items = feedback.all()
        week = [f for f in items if f["at"] >= time.time() - 7 * 86400]
        return {"good": sum(f["good"] for f in items), "bad": sum(not f["good"] for f in items),
                "week_good": sum(f["good"] for f in week), "week_bad": sum(not f["good"] for f in week),
                "recent_bad": [f["answer"][:160] for f in items if not f["good"]][-5:]}

    @app.get("/api/feedback/examples")
    async def feedback_examples() -> Response:
        """Thumbs up and down as training examples (JSON Lines): the start of a better or fine-tuned brain. The user's
        own notes on a thumbs-down are the correction to learn from. Stays on this computer unless they share it."""
        lines = [json.dumps({"question": f.get("question", ""), "answer": f["answer"], "good": f["good"],
                             "correction": f.get("note", ""), "at": f["at"]}, ensure_ascii=False)
                 for f in feedback.all() if f.get("answer")]
        audit("feedback.exported", {"examples": len(lines)})
        return Response("\n".join(lines) + ("\n" if lines else ""), media_type="application/jsonl",
                        headers={"Content-Disposition": 'attachment; filename="atlas-examples.jsonl"'})

    @app.get("/api/today")
    async def what_changed_today() -> dict[str, Any]:
        """What happened today, from Atlas's own activity log: files changed, missions, reminders, memories, alerts."""
        start = datetime.combine(datetime.now().date(), datetime.min.time()).timestamp()
        rows = [r for r in audit.tail(5000) if r.get("at", 0) >= start]
        files = sorted({str((r["detail"].get("arguments") or {}).get("path") or "") for r in rows
                        if r["action"] == "tool.run" and r["detail"].get("tool") in
                        ("files_write", "files_move", "doc_word", "doc_sheet", "doc_slides", "doc_pdf")} - {""})
        count = lambda a: sum(1 for r in rows if r["action"] == a)  # noqa: E731
        return {"files": files, "missions_started": count("mission.started"), "missions_finished": count("mission.finished"),
                "reminders": count("reminder.due"), "memories": sum(1 for r in rows if r["action"] == "tool.done"
                                                                    and r["detail"].get("tool") == "memory_save"
                                                                    and r["detail"].get("ok")),
                "tools": count("tool.run"), "alerts": count("guardian.alert"), "asked": count("approval.allowed")
                + count("approval.denied")}

    @app.get("/api/log")
    async def log_for_help() -> Response:
        """The end of Atlas's log, with keys removed, to paste when asking for help ("Copy my log")."""
        from . import __version__

        try:
            tail = (data_dir() / "atlas.log").read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
        except OSError:
            tail = ["(no log yet)"]
        head = [f"Atlas {__version__} on {sys.platform}", f"Brain: {settings().active_provider() or 'none'}", ""]
        return Response(assistant.redact("\n".join(head + tail)), media_type="text/plain")

    @app.get("/api/suggestions")
    async def suggestions_now() -> dict[str, Any]:
        s = settings()
        if s.proactivity == "quiet" or s.guest:  # a guest is not shown the owner's things
            return {"level": s.proactivity, "items": []}
        items = suggestions(data_dir(), todos.all(), calendar, memory=memory,
                            requests=_past_requests(), workflows=[w["name"] for w in workflows.all()])
        return {"level": s.proactivity, "items": items + ladder_offers()}

    def _past_requests() -> list[tuple[float, str]]:
        """What the user asked in the last two weeks: this conversation and the archived ones."""
        from .extras import archive_dir

        since = time.time() - 14 * 86400
        out = [(m.get("at", 0), m["text"]) for m in assistant.transcript if m.get("role") == "user" and m.get("text")]
        for f in sorted(archive_dir().glob("*.json"))[-60:]:
            if f.stat().st_mtime < since:
                continue
            try:
                out += [(m.get("at", 0), m["text"]) for m in json.loads(f.read_text(encoding="utf-8"))
                        if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("text"), str)]
            except (OSError, ValueError):
                continue
        return [(t, x) for t, x in out if t >= since]

    @app.get("/api/usage")
    async def usage_report() -> dict[str, Any]:
        return usage.report()

    @app.get("/api/todos")
    async def todos_list() -> list[dict[str, Any]]:
        return todos.open()

    @app.get("/api/backups")
    async def backups_list() -> list[dict[str, Any]]:
        return backup.list_backups()

    @app.post("/api/backups")
    async def backup_now() -> dict[str, Any]:
        name = f"atlas-{time.strftime('%Y-%m-%d-%H%M%S')}-manual.zip"
        write_private(backup.backups_dir() / name, await asyncio.to_thread(backup.make_zip))
        audit("backup.made", {"name": name})
        return {"name": name, "backups": backup.list_backups()}

    @app.get("/api/export")
    async def export_all() -> Response:
        data = await asyncio.to_thread(backup.make_zip, True)
        audit("data.exported", {"bytes": len(data)})
        return Response(data, media_type="application/zip",
                        headers={"content-disposition": f'attachment; filename="atlas-export-{time.strftime("%Y-%m-%d")}.zip"'})

    @app.post("/api/sync")
    async def sync(body: SyncBody) -> dict[str, Any]:
        """Settings, memory and the rest (never keys or passwords) through a folder both computers see."""
        s = settings()
        folder = (body.folder or s.sync_folder or "").strip()
        p = Path(folder).expanduser()
        if not folder or not p.is_absolute() or not (p.is_dir() or (body.direction == "push" and p.parent.is_dir())):
            raise HTTPException(400, "Choose a folder both computers can see, for example your OneDrive folder.")
        if body.folder and body.folder.strip() != s.sync_folder:
            s.sync_folder = str(p)
            save(s)
        try:
            if body.direction == "push":
                r = await asyncio.to_thread(backup.sync_push, p)
                audit("sync.sent", {"folder": str(p), "bytes": r["bytes"]})
                return {"sent": True, "note": "Sent. On the other computer, choose the same folder and press Take from "
                        "sync folder. Your AI keys and passwords are not included; enter them there once."}
            r = await asyncio.to_thread(backup.sync_pull, p)
        except ToolError as exc:
            raise HTTPException(400, str(exc))
        audit("sync.taken", {"folder": str(p), "files": len(r["imported"]), "from": r["from"]})
        return r | {"note": f"Taken from {r['from']}; what was here is backed up. Restart Atlas to use everything."}

    @app.post("/api/import")
    async def import_all(body: ImportBody) -> dict[str, Any]:
        try:
            raw = base64.b64decode(body.zip, validate=True)
            result = await asyncio.to_thread(backup.import_zip, raw)
        except (ValueError, binascii.Error):
            raise HTTPException(400, "That is not an Atlas export.")
        except ToolError as exc:
            raise HTTPException(400, str(exc))
        audit("data.imported", {"files": len(result["imported"]), "backup_before": result["backup_before"]})
        return result | {"note": "Restart Atlas to use everything that was imported."}

    def tripwire(why: str) -> None:  # the assistant saw something wrong: stop everything and say why
        state["stopped"] = True
        write_private(stop_flag, json.dumps({"at": time.time(), "tripwire": why}))
        for m in missions().all():
            if m["status"] in ("planning", "running", "verifying"):
                missions().stop(m["id"])
        assistant.deny_all()
        alert(f"Atlas stopped itself (a tripwire): {why}. Look at the Activity page, then unlock if all is well.")
        audit("stop.tripwire", {"why": why})

    assistant.tripped = tripwire

    @app.post("/api/guard/stop")
    async def guard_stop(request: Request) -> dict[str, Any]:
        """The independent watchdog stops everything; only it has the key (nothing in the window or the AI does)."""
        import hmac

        key = getattr(app.state, "guard_token", "")
        if not key or not hmac.compare_digest(request.headers.get("x-atlas-guard", ""), key):
            raise HTTPException(403, "Only Atlas's watchdog can do this.")
        body = await request.json()
        tripwire("the independent watchdog saw that " + str(body.get("why", "something went wrong"))[:200])
        return {"stopped": True}

    @app.post("/api/stop-everything")
    async def stop_everything() -> dict[str, Any]:
        state["stopped"] = True
        write_private(stop_flag, json.dumps({"at": time.time()}))
        stopped = [m["id"] for m in missions().all() if m["status"] in ("planning", "running", "verifying")]
        for mid in stopped:
            missions().stop(mid)
        refused = assistant.deny_all()
        audit("stop.everything", {"missions": stopped, "approvals_refused": refused})
        return {"stopped": True, "missions_stopped": len(stopped), "approvals_refused": refused}

    @app.post("/api/unlock")
    async def unlock() -> dict[str, Any]:
        state["stopped"] = False
        stop_flag.unlink(missing_ok=True)
        audit("stop.unlocked", {})
        return {"stopped": False}

    @app.post("/api/missions")
    async def missions_start(body: MissionBody) -> dict[str, Any]:
        if state["stopped"]:
            raise HTTPException(409, "Atlas is stopped (Stop everything). Unlock it first.")
        try:
            return missions().start(body.objective, mission_note(body.objective))
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/missions/{mid}")
    async def mission_get(mid: str) -> dict[str, Any]:
        try:
            return missions().get(mid)
        except KeyError:
            raise HTTPException(404, "No such mission.")

    @app.post("/api/missions/{mid}/{action}")
    async def mission_act(mid: str, action: str) -> dict[str, Any]:
        try:
            if action == "stop":
                return missions().stop(mid)
            if action == "resume":
                return missions().resume(mid)
        except KeyError:
            raise HTTPException(404, "No such mission.")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        raise HTTPException(404, "Unknown action.")

    @app.get("/api/updates")
    async def updates_check() -> dict[str, Any]:
        """Only when the user presses Check for updates: is a newer Atlas published? Nothing is downloaded."""
        from .updates import check

        if settings().offline:
            raise HTTPException(409, "Offline mode is on, so Atlas does not go online to check for updates.")
        try:
            r = await check()
        except ToolError as exc:
            raise HTTPException(502, str(exc))
        audit("updates.checked", {"latest": r.get("latest"), "newer": r["newer"]})
        from .updater import last_result

        return r | {"last_update": last_result(data_dir())}

    @app.post("/api/updates/install")
    async def updates_install() -> dict[str, Any]:
        """Update now: download and check the new installer, keep this version's, and hand over to the helper that
        installs, runs the self-test and puts this version back if anything fails."""
        from . import __version__, updater, updates

        if settings().offline:
            raise HTTPException(409, "Offline mode is on, so Atlas does not go online to update.")
        if not getattr(sys, "frozen", False) or sys.platform != "win32":
            raise HTTPException(400, "Only the installed Atlas on Windows updates itself.")
        try:
            new = await updates.release("latest")
            if not new or updates.version_tuple(str(new.get("tag_name", ""))) <= updates.version_tuple(__version__):
                raise ToolError(f"You have the latest Atlas ({__version__}).")
            folder = data_dir() / "updates"
            url, sha = await asyncio.to_thread(updater.installer_of, new)
            new_setup = await asyncio.to_thread(updater.download, url, sha, folder / url.rsplit("/", 1)[-1])
            old_setup = None
            mine = await updates.release(f"v{__version__}")
            if mine:  # this version's installer, for the way back
                try:
                    ourl, osha = await asyncio.to_thread(updater.installer_of, mine)
                    old_setup = await asyncio.to_thread(updater.download, ourl, osha, folder / ourl.rsplit("/", 1)[-1])
                except ToolError:
                    old_setup = None
        except ToolError as exc:
            raise HTTPException(400, str(exc))
        version = str(new["tag_name"]).lstrip("v")
        audit("updates.started", {"to": version, "rollback": bool(old_setup)})
        updater.launch(new_setup, old_setup, Path(sys.executable), data_dir(), version)
        return {"started": True, "version": version, "rollback": bool(old_setup),
                "note": f"Updating to Atlas {version}: Atlas closes, installs, checks itself and opens again"
                        + (" (if anything fails, this version is put back)." if old_setup else
                           ". This version's installer is not on GitHub, so there is no automatic way back.")}

    @app.get("/api/capabilities")
    async def capabilities() -> dict[str, Any]:
        from .capabilities import CAPABILITIES, summary

        return {"items": CAPABILITIES, "summary": summary()}

    @app.post("/api/privacy/erase")
    async def erase(body: EraseBody) -> dict[str, Any]:
        """Delete stored information and every copy Atlas keeps of it. Settings and keys are not touched here."""
        import shutil

        unknown = [w for w in body.what if w not in ERASABLE]
        if unknown:
            raise HTTPException(400, f"Unknown: {', '.join(unknown)}. Choose from {', '.join(ERASABLE)}.")
        done = []
        for w in body.what:
            for name in ERASABLE[w]:
                p = data_dir() / name
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                elif p.exists():
                    p.unlink()
            done.append(w)
        if "conversations" in done:
            assistant.history, assistant.history_provider, assistant.transcript = [], None, []
        if "missions" in done:
            for t in list(missions_box.get("m").tasks.values()) if "m" in missions_box else []:
                t.cancel()
            missions_box.pop("m", None)
        if "activity" not in done:
            audit("privacy.erased", {"what": done})
        return {"erased": done}

    @app.get("/api/alerts")
    async def alerts_due() -> list[dict[str, Any]]:
        if quiet_now(settings()):  # quiet hours: alerts wait too
            return []
        out = list(alerts)
        alerts.clear()
        return out

    @app.get("/api/watches")
    async def watches_list() -> list[dict[str, Any]]:
        return [{k: w[k] for k in ("id", "target", "every_minutes", "changes", "last_change", "error", "checked")}
                for w in app.state.watches.all()]

    @app.delete("/api/watches/{wid}")
    async def watch_remove(wid: str) -> dict[str, Any]:
        if not app.state.watches.remove(wid):
            raise HTTPException(404, "No such watch.")
        return {"ok": True}

    @app.get("/api/vault")
    async def vault(q: str) -> list[dict[str, Any]]:
        try:
            return vault_search(q[:300], memory, decisions, assistant.transcript)
        except ToolError as exc:
            raise HTTPException(400, str(exc))

    @app.get("/api/calendar")
    async def calendar_list(days: float = 31) -> list[dict[str, Any]]:
        return calendar.upcoming(min(max(days, 0), 366))

    @app.post("/api/calendar")
    async def calendar_add(body: EventBody) -> dict[str, Any]:
        try:
            start = parse_when(body.when)
            return calendar.add(body.title, start, body.minutes, body.location)
        except ToolError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/mail")
    async def mail_settings(body: MailBody) -> dict[str, Any]:
        s = settings()
        if body.from_addr and not daily_recipients_ok(body.from_addr):
            raise HTTPException(400, "The sender address does not look like an email address.")
        s.mail = {"host": body.host, "port": body.port, "security": body.security, "user": body.user.strip(),
                  "from_addr": body.from_addr.strip(), "imap_host": body.imap_host, "imap_port": body.imap_port}
        if body.password is not None:
            s.mail_password = body.password
        s.save()
        state["settings"] = s
        audit("mail.settings", {"host": body.host, "port": body.port, "security": body.security})
        return s.public()

    @app.post("/api/camera/look")
    async def camera_look(body: CameraBody) -> dict[str, Any]:
        """One picture the user took with the camera button; Atlas never turns the camera on by itself."""
        m = re.fullmatch(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)", body.image)
        if not m:
            raise HTTPException(400, "That is not a picture Atlas can read.")
        try:
            png, size = await asyncio.to_thread(camera_png, base64.b64decode(m.group(2)))
        except (ValueError, OSError) as exc:
            raise HTTPException(400, f"That picture could not be read ({type(exc).__name__}).")
        question = " ".join(body.question.split()) or "What do you see?"
        audit("camera.look", {"question": question, "size": size})
        try:
            answer = await assistant.look(png, question)
        except LLMError as exc:
            raise HTTPException(502, assistant.redact(str(exc)))
        shots = sorted((data_dir() / "camera").glob("*.png"))
        if shots:  # remembered, to find this picture again by what was in it
            pictures.add("camera", shots[-1].name, question, answer)
        now = time.time()
        assistant.transcript.append({"role": "user", "text": f"📷 {question}", "at": now})
        assistant.transcript.append({"role": "assistant", "text": answer, "tools": [{"tool": "camera", "ok": True}],
                                     "at": now})
        assistant._save()
        return {"answer": answer, "size": size}

    @app.get("/api/local-models")
    async def local_models() -> dict[str, Any]:
        try:
            return {"running": True, "models": await local_installed()}
        except ToolError as exc:
            return {"running": False, "models": [], "message": str(exc)}

    @app.get("/api/undo")
    async def undo_list() -> list[dict[str, Any]]:
        return builtin.changes()

    @app.post("/api/undo")
    async def undo_last() -> dict[str, Any]:
        try:
            done = builtin.undo_last()
        except ToolError as exc:
            raise HTTPException(409, str(exc))
        audit("undo", {"done": done})
        return {"ok": True, "done": done}

    @app.get("/api/graph")
    async def graph() -> dict[str, Any]:
        return knowledge_graph(memory, decisions, contacts, workflows)

    @app.get("/api/decisions")
    async def decisions_list() -> list[dict[str, Any]]:
        return decisions.all()

    @app.get("/api/contacts")
    async def contacts_list() -> list[dict[str, Any]]:
        return contacts.all()

    @app.get("/api/triggers")
    async def triggers_list() -> dict[str, Any]:
        from .triggers import EVENTS

        return {"triggers": triggers.all(), "events": EVENTS}

    @app.delete("/api/triggers/{tid}")
    async def trigger_remove(tid: str) -> dict[str, Any]:
        if not triggers.remove(tid):
            raise HTTPException(404, "No such trigger.")
        audit("trigger.removed", {"id": tid})
        return {"triggers": triggers.all()}

    @app.get("/api/workflows")
    async def workflows_list() -> list[dict[str, Any]]:
        return workflows.all()

    @app.post("/api/workflows/{wid}/run")
    async def workflow_run(wid: str) -> dict[str, Any]:
        try:
            w = workflows.get(wid)
        except ToolError as exc:
            raise HTTPException(404, str(exc))
        return missions().start(workflows.objective_for(w, ""))

    @app.delete("/api/items/{kind}/{item_id}")
    async def remove_item(kind: str, item_id: str) -> dict[str, Any]:
        box = {"decisions": decisions, "contacts": contacts, "workflows": workflows, "calendar": calendar}.get(kind)
        if box is None or not box.remove(item_id):
            raise HTTPException(404, "Not found.")
        audit(f"{kind}.removed", {"id": item_id})
        return {"ok": True}

    @app.post("/api/workflows/from-mission/{mid}")
    async def mission_to_workflow(mid: str, body: WorkflowBody) -> dict[str, Any]:
        try:
            m = missions().get(mid)
        except KeyError:
            raise HTTPException(404, "No such mission.")
        return workflows.save(body.name, m["objective"], [st["title"] for st in m["steps"]])

    @app.get("/api/tools/record")
    async def tool_record() -> dict[str, Any]:
        return {"tools": record.table(), "unreliable": record.unreliable()}

    @app.post("/api/selftest")
    async def selftest() -> dict[str, Any]:
        run = await asyncio.to_thread(bench.run)
        if run["total"] and run["passed"] == run["total"]:  # this setup works: a version to go back to
            await asyncio.to_thread(versions.mark_good)
        if run["regressions"]:
            alert("Self-test regression: " + ", ".join(run["regressions"]))
        return run

    @app.get("/api/proposals")
    async def proposals_list() -> list[dict[str, str]]:
        return await asyncio.to_thread(improve)

    @app.get("/api/selftest")
    async def selftest_history() -> list[dict[str, Any]]:
        return bench.history()[-20:]

    @app.get("/api/guardian")
    async def guardian_state() -> dict[str, Any]:
        g = app.state.guardian
        return {"last_at": g.last_at, "findings": g.last, "interval": g.interval}

    @app.get("/api/memory")
    async def memory_list() -> dict[str, Any]:
        return {"items": memory.all(), "workspace": str(workspace())}

    @app.patch("/api/memory/{item_id}")
    async def memory_change(item_id: str, body: MemoryBody) -> dict[str, Any]:
        try:
            memory.update(item_id, body.privacy, body.important)
        except ToolError as exc:
            raise HTTPException(404, str(exc))
        audit("memory.changed", {"id": item_id, **body.model_dump(exclude_none=True)})
        return {"items": memory.all(), "workspace": str(workspace())}

    @app.delete("/api/memory/{item_id}")
    async def memory_forget(item_id: str) -> dict[str, Any]:
        if not memory.forget(item_id):
            raise HTTPException(404, "No such note.")
        audit("memory.forgotten", {"id": item_id})
        return {"items": memory.all(), "workspace": str(workspace())}

    @app.get("/api/activity")
    async def activity() -> list[dict[str, Any]]:
        return audit.tail()

    # ------------------------------------------------------------------ MCP servers
    @app.get("/api/mcp/servers")
    async def mcp_list() -> dict[str, Any]:
        return mcp_view()

    @app.post("/api/mcp/import")
    async def mcp_import(body: McpImportBody) -> dict[str, Any]:
        try:
            added = registry.import_text(body.text)
        except McpError as exc:
            raise HTTPException(400, str(exc))
        audit("mcp.imported", {"names": added})
        return mcp_view() | {"added": added}

    @app.post("/api/mcp/servers/{name}/enabled")
    async def mcp_enabled(name: str, body: McpEnabledBody) -> dict[str, Any]:
        try:
            registry.set_enabled(name, body.enabled)
        except (ToolError, McpError) as exc:
            raise HTTPException(404, str(exc))
        audit("mcp.enabled" if body.enabled else "mcp.disabled", {"name": name})
        return mcp_view()

    @app.delete("/api/mcp/servers/{name}")
    async def mcp_remove(name: str) -> dict[str, Any]:
        if not registry.remove(name):
            raise HTTPException(404, "No such server.")
        audit("mcp.removed", {"name": name})
        return mcp_view()

    @app.post("/api/mcp/servers/{name}/doctor")
    async def mcp_doctor(name: str, probe: bool = False) -> dict[str, Any]:
        try:
            report = await registry.doctor(name, probe=probe)
        except ToolError as exc:
            raise HTTPException(404, str(exc))
        except McpError as exc:
            raise HTTPException(500, str(exc))
        audit("mcp.doctor", {"name": name, "probe": probe, "ok": report["ok"]})
        return report

    @app.get("/api/mcp/presets")
    async def mcp_presets() -> list[dict[str, Any]]:
        return [{"id": k, "name": v["name"], "about": v["about"], "fields": v["fields"]} for k, v in PRESETS.items()]

    @app.post("/api/mcp/presets/{preset}")
    async def mcp_add_preset(preset: str, body: McpPresetBody) -> dict[str, Any]:
        try:
            cfg = registry.upsert(body.name or preset, preset_config(preset, body.values))
        except McpError as exc:
            raise HTTPException(400, str(exc))
        audit("mcp.added", {"name": cfg.name, "preset": preset})
        return mcp_view()

    # ------------------------------------------------------------------ the window
    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(UI_DIR / "index.html")

    @app.get("/{name}")
    async def asset(name: str) -> FileResponse:
        allowed = {"app.js", "style.css", "icon.png", "favicon.ico"}
        if name not in allowed:
            raise HTTPException(404)
        p = UI_DIR / ("icon.png" if name == "favicon.ico" else name)
        return FileResponse(p)

    apply_shapes(tools)  # every tool is registered by now
    return app


def first_run_note() -> None:
    """Create the settings file on first run so the data folder is obviously Atlas's."""
    p = Settings.path()
    if not p.exists():
        Settings().save()
    readme = data_dir() / "README.txt"
    if not readme.exists():
        write_private(readme, "Atlas keeps its settings, MCP servers and activity log here. "
                              "Delete this folder to reset Atlas completely.\n")
