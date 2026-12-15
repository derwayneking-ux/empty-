"""Seeing and operating the parts of a window: buttons, menus, text fields, checkboxes, tabs, and browser tabs.

This uses Windows UI Automation, the accessibility interface that screen readers and Inspect.exe use, through
comtypes. Classic Windows controls, WinForms, WPF, UWP and Chromium browsers (Edge, Chrome) all report their controls
this way.

- Listing what is in a window, and listing browser tabs: no prompt (like a screenshot, it only reads).
- Pressing, filling in, switching or closing: Control, so Atlas asks first.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Protocol

from .security import Risk
from .tools import Tool, ToolError, ToolResult, _obj

WINDOWS = sys.platform == "win32"

CONTROL_TYPES = {
    50000: "Button", 50001: "Calendar", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink",
    50006: "Image", 50007: "ListItem", 50008: "List", 50009: "Menu", 50010: "MenuBar", 50011: "MenuItem",
    50012: "ProgressBar", 50013: "RadioButton", 50014: "ScrollBar", 50015: "Slider", 50016: "Spinner",
    50017: "StatusBar", 50018: "Tab", 50019: "TabItem", 50020: "Text", 50021: "ToolBar", 50022: "ToolTip",
    50023: "Tree", 50024: "TreeItem", 50025: "Custom", 50026: "Group", 50027: "Thumb", 50028: "DataGrid",
    50029: "DataItem", 50030: "Document", 50031: "SplitButton", 50032: "Window", 50033: "Pane", 50034: "Header",
    50035: "HeaderItem", 50036: "Table", 50037: "TitleBar", 50038: "Separator",
}
TYPE_IDS = {v.lower(): k for k, v in CONTROL_TYPES.items()}
MAX_ITEMS = 400


class Element(Protocol):
    name: str
    type: str
    id: str
    enabled: bool
    offscreen: bool

    def value(self) -> str | None: ...
    def read_only(self) -> bool: ...
    def set_value(self, text: str) -> bool: ...
    def checked(self) -> bool | None: ...
    def selected(self) -> bool | None: ...
    def invoke(self) -> bool: ...
    def toggle(self) -> bool: ...
    def select(self) -> bool: ...
    def expand(self) -> bool: ...


class Backend(Protocol):
    def windows(self) -> list[Any]: ...
    def window_name(self, w: Any) -> str: ...
    def descendants(self, w: Any, kind: str) -> list[Element]: ...
    def focus(self, w: Any) -> None: ...
    def keys(self, combo: str) -> None: ...


# --------------------------------------------------------------------------- the real thing (Windows)


class _ComElement:
    INVOKE, VALUE, EXPAND, SELECTION_ITEM, TOGGLE = 10000, 10002, 10005, 10010, 10015

    def __init__(self, uia_mod: Any, e: Any):
        self._m, self._e = uia_mod, e
        self.name = e.CurrentName or ""
        self.type = CONTROL_TYPES.get(e.CurrentControlType, "Custom")
        self.id = e.CurrentAutomationId or ""
        self.enabled = bool(e.CurrentIsEnabled)
        self.offscreen = bool(e.CurrentIsOffscreen)

    def _pattern(self, pid: int, iface: str) -> Any:
        try:
            p = self._e.GetCurrentPattern(pid)
        except Exception:  # noqa: BLE001 - not supported
            return None
        return p.QueryInterface(getattr(self._m, iface)) if p else None

    def value(self):
        p = self._pattern(self.VALUE, "IUIAutomationValuePattern")
        return p.CurrentValue if p else None

    def read_only(self):
        p = self._pattern(self.VALUE, "IUIAutomationValuePattern")
        return bool(p.CurrentIsReadOnly) if p else True

    def set_value(self, text):
        p = self._pattern(self.VALUE, "IUIAutomationValuePattern")
        if not p:
            return False
        p.SetValue(text)
        return True

    def checked(self):
        p = self._pattern(self.TOGGLE, "IUIAutomationTogglePattern")
        return (p.CurrentToggleState == 1) if p else None

    def selected(self):
        p = self._pattern(self.SELECTION_ITEM, "IUIAutomationSelectionItemPattern")
        return bool(p.CurrentIsSelected) if p else None

    def _do(self, pid, iface, method):
        p = self._pattern(pid, iface)
        if not p:
            return False
        getattr(p, method)()
        return True

    def invoke(self):
        return self._do(self.INVOKE, "IUIAutomationInvokePattern", "Invoke")

    def toggle(self):
        return self._do(self.TOGGLE, "IUIAutomationTogglePattern", "Toggle")

    def select(self):
        return self._do(self.SELECTION_ITEM, "IUIAutomationSelectionItemPattern", "Select")

    def expand(self):
        return self._do(self.EXPAND, "IUIAutomationExpandCollapsePattern", "Expand")


class _ComBackend:
    CHILDREN, DESCENDANTS, CONTROL_TYPE_PROPERTY = 2, 4, 30003

    def __init__(self):
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        self._comtypes = comtypes
        self.m = comtypes.client.GetModule("UIAutomationCore.dll")
        self.uia = comtypes.client.CreateObject(self.m.CUIAutomation, interface=self.m.IUIAutomation)

    def close(self) -> None:
        self.uia = None
        self._comtypes.CoUninitialize()

    def _all(self, el: Any, scope: int, cond: Any) -> list[Any]:
        arr = el.FindAll(scope, cond)
        return [arr.GetElement(i) for i in range(arr.Length)]

    def windows(self):
        return self._all(self.uia.GetRootElement(), self.CHILDREN, self.uia.CreateTrueCondition())

    def window_name(self, w):
        return w.CurrentName or ""

    def window_class(self, w):
        return w.CurrentClassName or ""

    def descendants(self, w, kind):
        tid = TYPE_IDS.get(kind.lower()) if kind else None
        cond = self.uia.CreatePropertyCondition(self.CONTROL_TYPE_PROPERTY, tid) if tid else self.uia.CreateTrueCondition()
        out = []
        for e in self._all(w, self.DESCENDANTS, cond):
            out.append(_ComElement(self.m, e))
            if len(out) >= MAX_ITEMS * 4:
                break
        return out

    def focus(self, w):
        try:
            w.SetFocus()
        except Exception:  # noqa: BLE001 - some windows refuse focus; the keys may still reach them
            pass

    def keys(self, combo):
        from .computer import press_keys

        press_keys(combo)


def _backend() -> Backend:
    if not WINDOWS:
        raise ToolError("Operating the parts of a window works on Windows only.")
    try:
        return _ComBackend()
    except Exception as exc:  # noqa: BLE001
        raise ToolError(f"Windows UI Automation is not available here: {type(exc).__name__}: {exc}") from exc


# --------------------------------------------------------------------------- finding and acting


def _has(s: str | None, q: str) -> bool:
    return bool(s) and q.casefold() in s.casefold()


def describe(e: Element) -> dict[str, Any]:
    d: dict[str, Any] = {"name": e.name, "type": e.type, "id": e.id, "enabled": e.enabled}
    v = e.value()
    if v is not None:
        d["value"] = v
    c = e.checked()
    if c is not None:
        d["checked"] = c
    s = e.selected()
    if s is not None:
        d["selected"] = s
    return d


def _items(b: Backend, wins: list[Any], kind: str) -> list[Element]:
    out: list[Element] = []
    for w in wins:
        for e in b.descendants(w, kind):
            if e.offscreen and e.type != "TabItem":  # background browser tabs count as off screen but are real
                continue
            if not (e.name or e.id):
                continue
            if kind and e.type.lower() != kind.lower():
                continue
            out.append(e)
            if len(out) >= MAX_ITEMS:
                return out
    return out


# Controls remembered by several clues at once (automation ID, type, name, place among its kind), so a skill
# still finds a button after an app update renames it.
MEMORY: dict[str, dict[str, Any]] = {}
MEMORY_FILE: Path | None = None


def _key(window: str, q: str) -> str:
    return f"{window.strip().casefold()}|{q.strip().casefold()}"


def _load_memory() -> None:
    if MEMORY_FILE is not None and not MEMORY and MEMORY_FILE.is_file():
        try:
            MEMORY.update(json.loads(MEMORY_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass


def remember(window: str, q: str, e: Element, items: list[Element]) -> None:
    same = [x for x in items if x.type == e.type]
    MEMORY[_key(window, q)] = {"name": e.name, "id": e.id, "type": e.type,
                               "place": next((i for i, x in enumerate(same) if x is e), -1), "of": len(same)}
    if MEMORY_FILE is not None:
        try:
            MEMORY_FILE.write_text(json.dumps(dict(list(MEMORY.items())[-500:])), encoding="utf-8")
        except OSError:
            pass


def _ratio(a: str, b: str) -> float:
    import difflib

    return difflib.SequenceMatcher(None, a.casefold(), b.casefold()).ratio() if a and b else 0.0


def _find(items: list[Element], q: str, window: str = "") -> Element:
    q = q.strip()
    if not q:
        raise ToolError("Which control? Give its name.")
    for test in (lambda e: e.name == q, lambda e: e.id == q, lambda e: _has(e.name, q)):
        hit = next((e for e in items if test(e)), None)
        if hit is not None:
            return hit
    _load_memory()
    fp = MEMORY.get(_key(window, q))
    if fp:  # renamed since Atlas last used it: the same automation ID, or the same kind, place and a similar name
        if fp["id"]:
            hit = next((e for e in items if e.id == fp["id"] and e.type == fp["type"]), None)
            if hit is not None:
                return hit
        same = [e for e in items if e.type == fp["type"]]
        if 0 <= fp["place"] < len(same) and len(same) == fp["of"]:
            cand = same[fp["place"]]
            if max(_ratio(cand.name, fp["name"]), _ratio(cand.name, q)) >= 0.5:  # alike enough, never just the place
                return cand
    close = max(items, key=lambda e: _ratio(e.name, q), default=None)  # a near spelling ("Sav" for "Save")
    if close is not None and _ratio(close.name, q) >= 0.8:
        return close
    raise ToolError(f"Nothing called '{q}' in that window.")


def run(mode: str, window: str, target: str = "", text: str = "", kind: str = "", backend: Backend | None = None) -> Any:
    window = window.strip()
    if not window and mode != "popups":
        raise ToolError("Which window? Give a word from its title.")
    b = backend or _backend()
    try:
        wins = [w for w in b.windows() if mode == "popups" or _has(b.window_name(w), window)]
        if not wins and mode != "popups":
            raise ToolError(f"No open window has '{window}' in its title.")
        if mode == "list":
            return [describe(e) for e in _items(b, wins, kind)]
        if mode == "closetab":
            owner, e = None, None
            for w in wins:  # the window that holds the tab gets the keystroke
                try:
                    e, owner = _find(_items(b, [w], "TabItem"), target), w
                    break
                except ToolError:
                    continue
            if e is None:
                raise ToolError(f"No tab called '{target.strip()}' is open.")
            e.select()
            time.sleep(0.3)
            b.focus(owner)
            time.sleep(0.2)
            b.keys("ctrl+w")
            return {"did": "closed", "element": describe(e)}
        if mode == "popups":  # standard dialog boxes (Windows class #32770): their message and buttons
            out = []
            for w in wins:
                try:  # some windows refuse to answer (a COM error): skip them, keep looking
                    cls = getattr(b, "window_class", lambda _w: "")(w)
                    if cls != "#32770":
                        continue
                    kids = b.descendants(w, "")
                    out.append({"title": b.window_name(w),
                                "text": " ".join(e.name for e in kids if e.type == "Text" and e.name).strip(),
                                "buttons": [e.name for e in kids if e.type == "Button" and e.name and e.enabled]})
                except Exception:  # noqa: BLE001
                    continue
            return out
        items = _items(b, wins, kind)
        n = re.fullmatch(r"#?(\d{1,3})", target.strip())
        if n and not any(e.name == target.strip() for e in items):  # a number from the numbered list
            if not 1 <= int(n.group(1)) <= len(items):
                raise ToolError(f"There is no control number {n.group(1)} in that window ({len(items)} listed).")
            e = items[int(n.group(1)) - 1]
        else:
            e = _find(items, target, window)
        if mode in ("press", "fill") and target.strip():
            remember(window, target, e, items)
        if mode == "press":
            if not e.enabled:
                raise ToolError(f"'{e.name}' is greyed out.")
            for did, act in (("pressed", e.invoke), ("toggled", e.toggle), ("selected", e.select), ("opened", e.expand)):
                if act():
                    return {"did": did, "element": describe(e)}
            raise ToolError(f"'{e.name}' cannot be pressed.")
        if mode == "fill":
            if e.value() is None:
                raise ToolError(f"'{e.name or e.id}' is not a field that can be filled in.")
            if e.read_only():
                raise ToolError(f"'{e.name or e.id}' is read-only.")
            if not e.enabled:
                raise ToolError(f"'{e.name or e.id}' is greyed out.")
            e.set_value(text)
            return {"did": "filled", "element": describe(e)}
        raise ToolError(f"Unknown mode {mode}.")
    finally:
        close = getattr(b, "close", None)
        if backend is None and close:
            close()


BROWSERS = ("Edge", "Chrome", "Firefox", "Brave", "Opera")


def browser_window(browser: str) -> str:
    b = (browser or "Edge").strip()
    return next((x for x in BROWSERS if x.lower() == b.lower()), b)


def _line(e: dict[str, Any]) -> str:
    extra = []
    if e.get("value") not in (None, ""):
        extra.append(f"value: {str(e['value'])[:80]}")
    if "checked" in e:
        extra.append("checked" if e["checked"] else "not checked")
    if e.get("selected"):
        extra.append("selected")
    if not e.get("enabled", True):
        extra.append("greyed out")
    return f"- {e.get('type')}: {e.get('name') or e.get('id')}" + (f" ({', '.join(extra)})" if extra else "")


def build_uia_tools() -> dict[str, Tool]:
    s = {"type": "string"}

    async def elements(a):
        items = await asyncio.to_thread(run, "list", str(a.get("window", "")), kind=str(a.get("kind") or ""))
        lines = [f"{n}. {_line(e)[2:]}" for n, e in enumerate(items, 1)]  # numbered: press one by its number
        return ToolResult(True, "\n".join(lines) + "\n(To press one, give its number, e.g. ui_press name '#3'.)"
                          if lines else "No named controls found in that window.")

    async def popups(a):
        found = await asyncio.to_thread(run, "popups", "", kind="")
        if not found:
            return ToolResult(True, "No pop-up dialog is open.")
        return ToolResult(True, "\n".join(f"- \"{p['title']}\": {p['text'] or '(no message)'} Buttons: "
                                          f"{', '.join(p['buttons']) or 'none'}." for p in found)
                          + "\nAsk the user which button to press, then use ui_press with the pop-up's title.")

    async def press(a):
        r = await asyncio.to_thread(run, "press", str(a.get("window", "")), str(a.get("name", "")),
                                    kind=str(a.get("kind") or ""))
        return ToolResult(True, f"{r['did'].capitalize()} {r['element']['type']} '{r['element']['name']}'.")

    async def fill(a):
        r = await asyncio.to_thread(run, "fill", str(a.get("window", "")), str(a.get("field", "")), str(a.get("text", "")))
        return ToolResult(True, f"Filled in '{r['element']['name'] or r['element']['id']}'.")

    async def tabs(a):
        items = await asyncio.to_thread(run, "list", browser_window(str(a.get("browser") or "")), kind="TabItem")
        return ToolResult(True, "\n".join(f"- {t['name']}" + (" (current)" if t.get("selected") else "")
                                          for t in items) or "No tabs found.")

    async def switch(a):
        r = await asyncio.to_thread(run, "press", browser_window(str(a.get("browser") or "")), str(a.get("tab", "")),
                                    kind="TabItem")
        return ToolResult(True, f"Switched to the tab '{r['element']['name']}'.")

    async def close(a):
        r = await asyncio.to_thread(run, "closetab", browser_window(str(a.get("browser") or "")), str(a.get("tab", "")))
        return ToolResult(True, f"Closed the tab '{r['element']['name']}'.")

    read, control = (lambda a: Risk.READ), (lambda a: Risk.CONTROL)
    return {
        "ui_elements": Tool("ui_elements", "List the buttons, menus, fields, checkboxes and tabs in a window (by a word "
                            "from its title), with their state. Optional kind: Button, Edit, CheckBox, MenuItem, TabItem, "
                            "ListItem, ComboBox.", _obj({"window": s, "kind": s}, ["window"]), read, elements),
        "popups_list": Tool("popups_list", "The pop-up dialogs open now (Save changes? Are you sure?...): their message "
                            "and buttons, to ask the user what to press.", _obj({}, []), read, popups),
        "ui_press": Tool("ui_press", "Press a button or menu item, tick a checkbox or pick an item in a window, by its "
                         "name or its number in ui_elements' list ('#3'). The user approves it.", _obj({"window": s, "name": s, "kind": s}, ["window", "name"]),
                         control, press),
        "ui_fill": Tool("ui_fill", "Fill in a text field in a window, by the field's name. The user approves it.",
                        _obj({"window": s, "field": s, "text": s}, ["window", "field", "text"]), control, fill),
        "browser_tabs": Tool("browser_tabs", "List the open tabs of a browser (Edge by default, or Chrome, Firefox...).",
                             _obj({"browser": s}, []), read, tabs),
        "browser_tab_switch": Tool("browser_tab_switch", "Switch to a browser tab by (part of) its title. The user "
                                   "approves it.", _obj({"tab": s, "browser": s}, ["tab"]), control, switch),
        "browser_tab_close": Tool("browser_tab_close", "Close a browser tab by (part of) its title. The user approves it.",
                                  _obj({"tab": s, "browser": s}, ["tab"]), control, close),
    }
