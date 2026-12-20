"""'Watch me do this' (idea A111): while you show Atlas a task, it notes which app, window and control you use, and
turns that into the steps of a workflow you can name, check and run again.

Atlas notes only names: the app, the window title, and the button, menu or field you are on. It never records what
you type, field contents or the screen, and it skips password fields entirely. Watching runs only between "watch me"
and "stop", for 30 minutes at most.
"""

from __future__ import annotations

import asyncio
import sys
import time
from typing import Any, Callable

from .security import Risk
from .tools import Tool, ToolError, ToolResult

MAX_SECONDS = 1800
EVERY = 0.5


def sample() -> dict[str, str] | None:
    """What has the focus now (Windows): app, window title, and the focused control's name and kind."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    import psutil

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        app = psutil.Process(pid.value).name().removesuffix(".exe")
    except (psutil.Error, OSError):
        app = "?"
    out = {"app": app, "window": buf.value[:120], "control": "", "kind": ""}
    try:
        import comtypes.client

        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen.UIAutomationClient import CUIAutomation, IUIAutomation

        uia = comtypes.client.CreateObject(CUIAutomation, interface=IUIAutomation)
        el = uia.GetFocusedElement()
        if el and not el.CurrentIsPassword:
            out["control"], out["kind"] = (el.CurrentName or "")[:80], (el.CurrentLocalizedControlType or "")[:30]
    except Exception:  # noqa: BLE001 - the window alone is still useful
        pass
    return out


def steps_from(events: list[dict[str, str]], limit: int = 8) -> list[str]:
    """Group what was seen into readable steps, one per stretch of work in the same window."""
    groups: list[dict[str, Any]] = []
    for e in events:
        if e.get("app", "").lower() in ("atlas", "msedge") and "atlas" in e.get("window", "").lower():
            continue  # Atlas's own window
        if groups and groups[-1]["app"] == e["app"] and groups[-1]["window"] == e["window"]:
            g = groups[-1]
        else:
            g = {"app": e["app"], "window": e["window"], "used": []}
            groups.append(g)
        name = e.get("control", "").strip()
        if name and name not in g["used"]:
            g["used"].append(name)
    out = []
    for g in groups:
        where = g["app"] + (f" ({g['window']})" if g["window"] else "")
        out.append(f"In {where}: " + (", then ".join(f"'{u}'" for u in g["used"][:6]) if g["used"] else "switch to this window"))
    if len(out) > limit:  # keep the start and the end; the middle is summarised
        out = out[:limit - 2] + [f"… {len(out) - limit + 1} more windows …", out[-1]]
    return out


class WatchMe:
    def __init__(self, sampler: Callable[[], dict[str, str] | None] = sample, every: float = EVERY):
        self.sampler, self.every = sampler, every
        self.events: list[dict[str, str]] = []
        self.task: asyncio.Task | None = None
        self.started = 0.0

    @property
    def on(self) -> bool:
        return self.task is not None and not self.task.done()

    async def _loop(self) -> None:
        last = None
        while time.time() - self.started < MAX_SECONDS:
            try:
                now = await asyncio.to_thread(self.sampler)
            except Exception:  # noqa: BLE001
                now = None
            if now and now != last:
                self.events.append(now)
                last = now
            await asyncio.sleep(self.every)

    def start(self) -> None:
        if self.on:
            raise ToolError("Atlas is already watching. Say 'stop watching' when you are done.")
        self.events, self.started = [], time.time()
        self.task = asyncio.get_running_loop().create_task(self._loop())

    def stop(self) -> list[str]:
        if not self.on:
            raise ToolError("Atlas is not watching right now. Say 'watch me do this' first.")
        self.task.cancel()
        self.task = None
        return steps_from(self.events)


def build_watch_me_tools(watcher: WatchMe, save_workflow: Callable[[str, str, list[str]], dict[str, Any]]) -> dict[str, Tool]:
    async def start(a):
        if sys.platform != "win32" and watcher.sampler is sample:
            raise ToolError("Watching you work needs Windows.")
        watcher.start()
        return ToolResult(True, "Watching: show me the task now. I note only the app, window and the buttons or fields "
                          "you use, never what you type. Say 'stop watching' when you are done (30 minutes at most).")

    async def stop(a):
        steps = watcher.stop()
        if not steps:
            return ToolResult(True, "I did not see you use any other window, so there is nothing to save.")
        text = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
        name = " ".join(str(a.get("name") or "").split())[:60]
        if name:
            w = save_workflow(name, str(a.get("objective") or name), steps)
            return ToolResult(True, f"Saved as the workflow \"{w['name']}\":\n{text}\nCheck the steps; run it again "
                              "any time by its name.", {"steps": steps})
        return ToolResult(True, f"Here is what I saw:\n{text}\nGive it a name and I will save it as a workflow.",
                          {"steps": steps})

    return {
        "watch_me_start": Tool("watch_me_start", "Start watching the user do a task on the computer, to learn it as a "
                               "workflow (only app, window and control names; never typing).",
                               {"type": "object", "properties": {}}, lambda a: Risk.PERSONAL, start),
        "watch_me_stop": Tool("watch_me_stop", "Stop watching; list the steps seen and, with a name, save them as a "
                              "workflow.", {"type": "object", "properties": {"name": {"type": "string"},
                                                                             "objective": {"type": "string"}}},
                              lambda a: Risk.PERSONAL, stop),
    }
