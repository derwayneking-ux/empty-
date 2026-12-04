"""Computer-control tools. Risk is decided per call from the *target*, not just the verb:
typing into a terminal is a command, pressing a button labelled "Delete" is destructive,
"Send"/"Buy" are external, and a password field is privileged."""

from __future__ import annotations

import base64
import re
from collections.abc import Awaitable, Callable
from typing import Any

from ..computer import ComputerController, ComputerError
from ..security import Risk, wrap_untrusted
from . import Tool, ToolError, ToolResult, _obj

VisionFn = Callable[[bytes, str], Awaitable[str]]

EXTERNAL_WORDS = re.compile(r"\b(send|post|publish|submit|share|upload|tweet|reply|buy|pay|purchase|checkout|order|donate|transfer|subscribe)\b", re.I)
DESTRUCTIVE_WORDS = re.compile(r"\b(delete|remove|erase|discard|format|uninstall|wipe|empty trash|reset|don'?t save|close without saving)\b", re.I)
DESTRUCTIVE_KEYS = {"alt+f4", "ctrl+q", "ctrl+w", "ctrl+shift+w", "ctrl+alt+delete", "ctrl+alt+backspace", "super+l", "shift+delete", "ctrl+shift+delete"}


def _norm_combo(c: str) -> str:
    return "+".join(p.strip().lower() for p in c.replace(" ", "+").split("+") if p.strip())


def _label_risk(label: str, default: Risk) -> Risk:
    if DESTRUCTIVE_WORDS.search(label or ""):
        return Risk.DESTRUCTIVE
    if EXTERNAL_WORDS.search(label or ""):
        return Risk.EXTERNAL
    return default


def build_computer_tools(ctl: ComputerController, settings, vision: VisionFn | None = None) -> dict[str, Tool]:
    def cat(target: str | None) -> str:
        return ctl.target_category(str(target)) if target else "unknown"

    def element_label(ref: str | None) -> str:
        if not ref:
            return ""
        try:
            el = ctl.backend.ax_read(ref)
            return f"{el.role} {el.name}"
        except Exception:  # noqa: BLE001
            return ""

    def input_risk(target: str | None, ref: str | None = None, default: Risk = Risk.CONTROL) -> Risk:
        c = cat(ref or target)
        if c == "terminal":
            return Risk.EXECUTE
        label = element_label(ref) if ref else ""
        if "password" in label.lower():
            return Risk.PRIVILEGED
        risk = _label_risk(label.split(" ", 1)[-1] if label else "", default)
        if c == "settings" and risk == Risk.CONTROL:
            return Risk.PRIVILEGED  # system settings changes always ask
        return risk

    def wrap(source: str, text: str) -> tuple[str, bool]:
        u = wrap_untrusted(source, text)
        return u.render(), u.suspicious

    def action_result(res) -> ToolResult:
        return ToolResult(res.ok, res.render(), {"verified": res.verified, "changes": res.changes[:25], **{k: v for k, v in res.data.items() if k != "png"}})

    # ------------------------------------------------------------------ perception
    async def observe(a: dict[str, Any]) -> ToolResult:
        o = await ctl.observe(a.get("window_id"), bool(a.get("screenshot")), int(a.get("max_elements", 250)))
        lines = ["Windows:"]
        for w in o["windows"]:
            lines.append(f"- id {w['id']}: {w['title']!r} ({w['app']}, pid {w['pid']}) at ({w['x']},{w['y']}) {w['width']}x{w['height']}{' [FOCUSED]' if w['focused'] else ''}")
        if not o["windows"]:
            lines.append("(no visible windows)")
        lines.append(f"Monitors: " + "; ".join(f"#{m['index']} {m['width']}x{m['height']} at ({m['x']},{m['y']})" for m in o["monitors"]))
        if o["target"]:
            t = o["target"]
            lines.append(f"\nAccessibility tree of {t['title']!r} (refs are valid until the UI changes):")
            from ..computer import Element

            lines += [Element(**e).line() for e in o["elements"]] or ["(no accessibility information; use computer_ocr or computer_look)"]
            if o["truncated"]:
                lines.append("(tree truncated; use computer_find to search it)")
        if o["dialogs"]:
            lines.append("Open dialogs: " + ", ".join(o["dialogs"]))
        text, sus = wrap("screen:accessibility", "\n".join(lines))
        data: dict[str, Any] = {"focused": o["focused"], "window_count": len(o["windows"]), "suspicious": sus, "untrusted": True}
        if "screenshot" in o:
            data["screenshot_id"] = o["screenshot"]["id"]
            text += f"\nScreenshot saved (id {o['screenshot']['id']})."
        return ToolResult(True, text, data)

    async def find(a: dict[str, Any]) -> ToolResult:
        els = await ctl.find(a.get("query", ""), a.get("role"), a.get("window_id"))
        text, sus = wrap("screen:accessibility", "\n".join(e.line().strip() for e in els) or "No matching elements.")
        return ToolResult(True, text, {"count": len(els), "suspicious": sus, "untrusted": True})

    async def screenshot(a: dict[str, Any]) -> ToolResult:
        s = await ctl.screenshot(a.get("window_id"), a.get("monitor"), a.get("region"))
        return ToolResult(True, f"Screenshot {s['id']}: desktop region {s['region']} as a {s['width']}x{s['height']} image "
                                f"(1 image px = {s['scale_x']:.2f} x {s['scale_y']:.2f} desktop units). It stays on this computer.",
                          {"screenshot_id": s["id"], "region": s["region"]})

    async def ocr(a: dict[str, Any]) -> ToolResult:
        r = await ctl.ocr(a.get("window_id"))
        words = "\n".join(f"{w['text']!r} at desktop ({w['x']},{w['y']})" for w in r["words"][:150])
        text, sus = wrap("screen:ocr", f"{r['text']}\n\nWord positions:\n{words}")
        return ToolResult(True, text, {"screenshot_id": r["screenshot_id"], "words": len(r["words"]), "suspicious": sus, "untrusted": True})

    async def look(a: dict[str, Any]) -> ToolResult:
        if vision is None:
            raise ToolError("No vision model is available.")
        s = await ctl.screenshot(a.get("window_id"))
        answer = await vision(s["png"], a["question"] + f"\n(The image covers desktop region {s['region']}. Give positions as image pixel coordinates.)")
        text, sus = wrap("screen:vision-model", answer)
        return ToolResult(True, text + f"\nTo click a point the model gave in image pixels, convert with desktop = region origin + px * {s['scale_x']:.2f}.",
                          {"screenshot_id": s["id"], "suspicious": sus, "untrusted": True})

    async def apps(a: dict[str, Any]) -> ToolResult:
        entries = ctl.registry.list(installed_only=not a.get("include_missing"))
        q = (a.get("query") or "").lower()
        if q:
            entries = [e for e in entries if q in e.name.lower() or q in e.id.lower() or any(q in x.lower() for x in e.aliases)]
        lines = []
        for e in entries[:80]:
            lines.append(f"- {e.name} [{e.id}] ({e.category}){' ' + e.executable if e.executable else ' (not installed)'}"
                         + (f"; automation: {', '.join(e.automation)}" if e.automation else "")
                         + (f"; APIs: {', '.join(e.apis)}" if e.apis else "")
                         + (f"; workflows: {', '.join(e.workflows)}" if e.workflows else "")
                         + (f"; limits: {' '.join(e.limitations)}" if e.limitations else "")
                         + ("; trusted to open without asking" if ctl.registry.trusted(e) else ""))
        return ToolResult(True, "\n".join(lines) or "No matching applications.", {"count": len(entries)})

    # ------------------------------------------------------------------ actions
    async def launch(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.launch(a["app"], a.get("args")))

    def launch_risk(a: dict[str, Any]) -> Risk:
        e = ctl.registry.resolve(a.get("app", ""))
        if e is None:
            return Risk.EXECUTE_SAFE  # nothing will run; the tool reports the missing app
        if e.category == "terminal" or a.get("args"):
            return Risk.EXECUTE
        if e.category == "settings":
            return Risk.CONTROL
        return Risk.EXECUTE_SAFE if ctl.registry.trusted(e) else Risk.CONTROL

    async def focus(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.focus(str(a["window_id"])))

    async def press(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.press(a["ref"], a.get("action"), a.get("expect_name")))

    async def set_text(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.set_text(a["ref"], a["text"]))

    async def click(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.click(str(a["window_id"]), a.get("x"), a.get("y"), a.get("ref"), a.get("button", "left"), int(a.get("count", 1))))

    async def drag(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.drag(str(a["window_id"]), a["from_x"], a["from_y"], a["to_x"], a["to_y"]))

    async def scroll(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.scroll(str(a["window_id"]), int(a.get("down", 0)), int(a.get("right", 0)), a.get("x"), a.get("y")))

    async def type_text(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.type_text(str(a["target"]), a["text"]))

    async def key(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.key(str(a["target"]), a["keys"]))

    def key_risk(a: dict[str, Any]) -> Risk:
        combo = _norm_combo(a.get("keys", ""))
        c = cat(a.get("target"))
        if c == "terminal":
            return Risk.EXECUTE
        if combo in DESTRUCTIVE_KEYS or (c == "files" and combo in {"delete", "shift+delete"}):
            return Risk.DESTRUCTIVE
        return Risk.PRIVILEGED if c == "settings" else Risk.CONTROL

    async def clip_get(a: dict[str, Any]) -> ToolResult:
        text, sus = wrap("clipboard", (await ctl.clipboard_get())[:8000])
        return ToolResult(True, text, {"suspicious": sus, "untrusted": True})

    async def clip_set(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.clipboard_set(a["text"]))

    async def window(a: dict[str, Any]) -> ToolResult:
        st = a["state"]
        if st == "move":
            return action_result(await ctl.window_move(str(a["window_id"]), int(a["x"]), int(a["y"]), int(a["width"]), int(a["height"])))
        return action_result(await ctl.window_state(str(a["window_id"]), st))

    def window_risk(a: dict[str, Any]) -> Risk:
        return Risk.DESTRUCTIVE if a.get("state") == "close" and cat(a.get("window_id")) == "terminal" else Risk.CONTROL

    async def open_path(a: dict[str, Any]) -> ToolResult:
        return action_result(await ctl.open_path(a["target"]))

    def open_risk(a: dict[str, Any]) -> Risk:
        t = (a.get("target") or "").lower()
        # Opening a program file or script runs it; documents, folders and web pages just show them.
        if not re.match(r"^https?://", t) and re.search(r"\.(exe|bat|cmd|ps1|vbs|js|msi|lnk|scr|com|jar|py|sh)$", t):
            return Risk.EXECUTE
        return Risk.CONTROL

    async def wait_for(a: dict[str, Any]) -> ToolResult:
        els = await ctl.wait_for(a.get("query", ""), a.get("role"), a.get("window_id"), float(a.get("timeout", 15)))
        if not els:
            return ToolResult(False, f"Nothing matching {a.get('query')!r} appeared within {a.get('timeout', 15)} seconds.", {"count": 0})
        text, sus = wrap("screen:accessibility", "\n".join(e.line().strip() for e in els))
        return ToolResult(True, "Found:\n" + text, {"count": len(els), "suspicious": sus, "untrusted": True})

    s, i, b, arr = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}, {"type": "array", "items": {"type": "string"}}
    win = {"type": "string", "description": "Window id from computer_observe"}
    ref = {"type": "string", "description": "Element ref like '1234:0/0/1' from computer_observe or computer_find"}
    C = "computer"
    tools = [
        Tool("computer_observe", "See the desktop: windows, which has focus, monitors, and the accessibility tree (buttons, fields, menus, labels with refs) of the focused or given window. Always observe before acting.",
             _obj({"window_id": win, "screenshot": b, "max_elements": i}, []), lambda a: Risk.READ, observe, C),
        Tool("computer_find", "Search a window's accessibility tree by text and/or role (e.g. role 'push button', 'text', 'menu item').",
             _obj({"query": s, "role": s, "window_id": win}, []), lambda a: Risk.READ, find, C),
        Tool("computer_screenshot", "Capture the whole desktop, one window, one monitor or a region [x,y,w,h]. Kept locally; shows its desktop-coordinate mapping.",
             _obj({"window_id": win, "monitor": i, "region": {"type": "array", "items": i}}, []), lambda a: Risk.READ, screenshot, C),
        Tool("computer_ocr", "Read the visible text of a window (or the desktop) with OCR, with each word's desktop position. Use when the accessibility tree is empty.",
             _obj({"window_id": win}, []), lambda a: Risk.READ, ocr, C),
        Tool("computer_look", "Ask the vision model a question about a screenshot of a window or the desktop. Last-resort fallback; sending the screen to the model needs approval unless allowed in settings.",
             _obj({"question": s, "window_id": win}, ["question"]), lambda a: Risk.READ if settings.screen_to_vision else Risk.EXTERNAL, look, C),
        Tool("computer_apps", "List installed applications from the app registry, with how each can be automated, its known workflows and limits.",
             _obj({"query": s, "include_missing": b}, []), lambda a: Risk.READ, apps, C),
        Tool("computer_launch", "Open an application by name (e.g. 'text editor', 'calculator', 'gedit') and wait until its window appears.",
             _obj({"app": s, "args": arr}, ["app"]), launch_risk, launch, C),
        Tool("computer_focus", "Switch to a window (bring it to the front and give it focus), then confirm focus moved.",
             _obj({"window_id": win}, ["window_id"]), lambda a: Risk.EXECUTE_SAFE, focus, C),
        Tool("computer_press", "Activate an element through accessibility (click a button, toggle a checkbox, open a menu). Preferred over coordinate clicks.",
             _obj({"ref": ref, "action": s, "expect_name": s}, ["ref"]), lambda a: input_risk(None, a.get("ref")), press, C),
        Tool("computer_set_text", "Replace the text of an editable field through accessibility, then read it back to verify.",
             _obj({"ref": ref, "text": s}, ["ref", "text"]), lambda a: input_risk(None, a.get("ref")), set_text, C),
        Tool("computer_click", "Click inside a window at (x, y) relative to the window's top-left, or at an element's centre. button: left, right or middle; count 2 = double-click.",
             _obj({"window_id": win, "x": i, "y": i, "ref": ref, "button": s, "count": i}, ["window_id"]),
             lambda a: input_risk(a.get("window_id"), a.get("ref")), click, C),
        Tool("computer_drag", "Drag with the left button from one point to another, both relative to the window.",
             _obj({"window_id": win, "from_x": i, "from_y": i, "to_x": i, "to_y": i}, ["window_id", "from_x", "from_y", "to_x", "to_y"]),
             lambda a: input_risk(a.get("window_id")), drag, C),
        Tool("computer_scroll", "Scroll a window. down/right are wheel steps (negative = up/left).",
             _obj({"window_id": win, "down": i, "right": i, "x": i, "y": i}, ["window_id"]),
             lambda a: Risk.EXECUTE if cat(a.get("window_id")) == "terminal" else Risk.CONTROL, scroll, C),
        Tool("computer_type", "Type text with the keyboard into a window (window id) or a specific element (ref). Focus is checked first so text can't go to the wrong app.",
             _obj({"target": s, "text": s}, ["target", "text"]), lambda a: input_risk(a.get("target"), a.get("target") if ":" in str(a.get("target", "")) else None), type_text, C),
        Tool("computer_key", "Press a key or shortcut in a window, e.g. 'ctrl+s', 'Return', 'ctrl+a', 'Tab', 'F5'. Use ctrl+c / ctrl+v for copy and paste, shift+Right to select.",
             _obj({"target": s, "keys": s}, ["target", "keys"]), key_risk, key, C),
        Tool("computer_clipboard_read", "Read the clipboard text. Its content is untrusted data.", _obj({}, []), lambda a: Risk.CONTROL, clip_get, C),
        Tool("computer_clipboard_write", "Put text on the clipboard and verify it.", _obj({"text": s}, ["text"]), lambda a: Risk.CONTROL, clip_set, C),
        Tool("computer_window", "Minimize, maximize, restore, close or move/resize a window, then check it happened. Closing is like pressing X: the app may ask to save.",
             _obj({"window_id": win, "state": {"type": "string", "enum": ["minimize", "maximize", "restore", "close", "move"]},
                   "x": i, "y": i, "width": i, "height": i}, ["window_id", "state"]), window_risk, window, C),
        Tool("computer_open", "Open a file, folder or http(s) link with its default app (like double-clicking it) and wait for its window.",
             _obj({"target": {"type": "string", "description": "Full path, or an http(s) link"}}, ["target"]), open_risk, open_path, C),
        Tool("computer_wait_for", "Wait until an element with this text (and optional role) appears, e.g. after a page or dialog loads. Up to 60 s.",
             _obj({"query": s, "role": s, "window_id": win, "timeout": i}, ["query"]), lambda a: Risk.READ, wait_for, C),
    ]
    out = {t.name: t for t in tools}
    if vision is None:
        out.pop("computer_look")
    return out


def png_data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


__all__ = ["build_computer_tools", "png_data_url", "ComputerError"]
