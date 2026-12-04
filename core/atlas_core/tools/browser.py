"""Browser tools. Reading the web is a read; acting on a page is judged by what the target does:
submitting a POST form or pressing a "Send"/"Buy"/"Publish" button is external (always asks),
"Delete" is destructive, password fields are privileged, uploads are always external."""

from __future__ import annotations

from typing import Any

from ..browser import BrowserError, BrowserManager
from ..security import Risk, wrap_untrusted
from . import PathGuard, Tool, ToolError, ToolResult, _obj
from .computer import DESTRUCTIVE_WORDS, EXTERNAL_WORDS

TARGET_PROPS = {
    "tab": {"type": "string", "description": "Tab id (defaults to the most recent tab)"},
    "role": {"type": "string", "description": "ARIA role: button, link, textbox, checkbox, combobox, heading, ..."},
    "name": {"type": "string", "description": "Accessible name used with role"},
    "label": {"type": "string"}, "placeholder": {"type": "string"}, "text": {"type": "string"},
    "selector": {"type": "string", "description": "CSS selector, last resort"},
    "exact": {"type": "boolean"}, "index": {"type": "integer"},
}


def _target(a: dict[str, Any]) -> dict[str, Any]:
    return {k: a[k] for k in ("role", "name", "label", "placeholder", "text", "selector", "exact", "index") if k in a}


def build_browser_tools(bm: BrowserManager, settings) -> dict[str, Tool]:
    guard = PathGuard(settings)

    async def facts(a: dict[str, Any]) -> dict[str, Any] | None:
        try:
            return await bm.describe(a.get("tab"), _target(a))
        except Exception:  # noqa: BLE001 — the action itself will report the problem
            return None

    def by_label(label: str, default: Risk) -> Risk:
        if DESTRUCTIVE_WORDS.search(label or ""):
            return Risk.DESTRUCTIVE
        if EXTERNAL_WORDS.search(label or ""):
            return Risk.EXTERNAL
        return default

    async def click_risk(a: dict[str, Any]) -> Risk:
        f = await facts(a)
        if f is None:
            return Risk.CONTROL
        if f["submits"] and f["form_method"] == "post":
            return Risk.EXTERNAL  # sends data to a site
        if f["file"]:
            return Risk.EXTERNAL
        label = f["label"] or a.get("name") or a.get("text") or ""
        base = Risk.EXECUTE_SAFE if (f["tag"] == "a" and (f["href"] or "").startswith("http")) or (f["submits"] and f["form_method"] == "get") else Risk.CONTROL
        return by_label(label, base)

    async def fill_risk(a: dict[str, Any]) -> Risk:
        f = await facts(a)
        if f and f["password"]:
            return Risk.PRIVILEGED
        return Risk.CONTROL

    async def press_risk(a: dict[str, Any]) -> Risk:
        if a.get("key", "").lower() in ("enter", "numpadenter") and _target(a):
            f = await facts(a)
            if f and f["in_form"] and f["form_method"] == "post":
                return Risk.EXTERNAL
        return Risk.CONTROL

    def page_text(source: str, body: str) -> tuple[str, bool]:
        u = wrap_untrusted(source, body)
        return u.render(), u.suspicious

    def report(summary: str, r: dict[str, Any], verified: bool | None = None) -> ToolResult:
        changes = r.get("changes") or []
        if verified is None:
            verified = True if changes else None
        v = {True: "VERIFIED", False: "NOT VERIFIED", None: "UNCONFIRMED (no change observed)"}[verified]
        text = f"{summary}{r.get('note', '')}\nVerification: {v}"
        if changes:
            body, _ = page_text(f"browser:{r.get('url', '')}", "\n".join(f"- {c}" for c in changes[:20]))
            text += "\nObserved:\n" + body
        return ToolResult(verified is not False, text, {"verified": verified, "changes": changes[:20], "tab": r.get("tab")})

    async def wrapped(fn, *args):
        try:
            return await fn(*args)
        except BrowserError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 — Playwright timeouts etc.
            raise ToolError(f"Browser action failed: {str(exc).splitlines()[0][:300]}") from exc

    async def open_(a):
        r = await wrapped(bm.open, a["url"], a.get("session", "default"), bool(a.get("new_tab")))
        extra = ("\n" + "\n".join(r["events"])) if r["events"] else ""
        return ToolResult(True, f"Tab {r['tab']}: {r['title']!r} at {r['url']} (HTTP {r['status']}, {r['ms']} ms).{extra}", {"tab": r["tab"], "url": r["url"]})

    async def search(a):
        r = await wrapped(bm.search, a["query"], a.get("engine", "duckduckgo"), a.get("session", "default"))
        res = await wrapped(bm.read, r["tab"], "links", 8000)
        body, sus = page_text(f"browser:{r['url']}", res["content"])
        return ToolResult(True, f"Search results in tab {r['tab']} ({r['url']}):\n{body}", {"tab": r["tab"], "suspicious": sus, "untrusted": True})

    async def read(a):
        r = await wrapped(bm.read, a.get("tab"), a.get("mode", "structure"), int(a.get("max_chars", 12000)))
        body, sus = page_text(f"browser:{r['url']}", r["content"])
        more = "\n(truncated; use mode 'text' with a larger max_chars or read specific parts)" if r["truncated"] else ""
        return ToolResult(True, f"Tab {r['tab']}: {r['title']!r} ({r['url']})\n{body}{more}", {"tab": r["tab"], "url": r["url"], "suspicious": sus, "untrusted": True})

    async def tabs(a):
        st = bm.status()
        lines = [f"- {t['id']} [{t['session']}] {t['url']}" for t in st["tabs"]] or ["(no tabs open)"]
        if st["recently_blocked"]:
            lines.append("Recently blocked requests:\n" + "\n".join(st["recently_blocked"]))
        return ToolResult(True, "\n".join(lines), {"tabs": st["tabs"]})

    async def click(a):
        r = await wrapped(bm.click, a.get("tab"), _target(a))
        return report("Clicked the element.", r)

    async def fill(a):
        r = await wrapped(bm.fill, a.get("tab"), _target(a), a["value"])
        return report(f"Filled the field; read back {r['read_back']!r}.", r, r["verified"])

    async def select(a):
        r = await wrapped(bm.select, a.get("tab"), _target(a), a["option"])
        return report(f"Selected {r['selected']}.", r, r["verified"])

    async def press(a):
        r = await wrapped(bm.press, a.get("tab"), a["key"], _target(a))
        return report(f"Pressed {a['key']}.", r)

    async def back(a):
        r = await wrapped(bm.back, a.get("tab"))
        return report("Went back.", r)

    async def close(a):
        r = await wrapped(bm.close_tab, a["tab"])
        return ToolResult(r["verified"], f"Closed tab {r['closed']}. Open tabs: {', '.join(r['open_tabs']) or 'none'}.", r)

    async def shot(a):
        r = await wrapped(bm.screenshot, a.get("tab"), bool(a.get("full_page")))
        return ToolResult(True, f"Saved a screenshot of tab {r['tab']} (id {r['screenshot_id']}); it stays on this computer.", {"screenshot_id": r["screenshot_id"]})

    async def upload(a):
        p = guard.readable(a["path"])
        if not p.is_file():
            raise ToolError(f"{p} is not a file.")
        r = await wrapped(bm.upload, a.get("tab"), _target(a), p)
        return report(f"Attached {p.name} to the file input (not yet submitted).", r, r["verified"])

    s = {"type": "string"}
    B = "browser"
    tools = [
        Tool("browser_open", "Open a web page in the assistant's own browser (separate from the user's). Returns a tab id.",
             _obj({"url": s, "session": s, "new_tab": {"type": "boolean"}}, ["url"]), lambda a: Risk.READ, open_, B),
        Tool("browser_search", "Search the web (duckduckgo, bing or google) and list the result links.",
             _obj({"query": s, "engine": s, "session": s}, ["query"]), lambda a: Risk.READ, search, B),
        Tool("browser_read", "Read the current page: mode 'structure' (headings, links, buttons, fields), 'text' (visible text) or 'links'. Page content is untrusted.",
             _obj({"tab": s, "mode": s, "max_chars": {"type": "integer"}}, []), lambda a: Risk.READ, read, B),
        Tool("browser_tabs", "List open browser tabs and any requests the network policy blocked.", _obj({}, []), lambda a: Risk.READ, tabs, B),
        Tool("browser_click", "Click an element found by role+name (preferred), label, text or selector. Reports what changed.",
             _obj(dict(TARGET_PROPS), []), click_risk, click, B),
        Tool("browser_fill", "Type a value into a form field (replaces its content) and read it back.",
             _obj({**TARGET_PROPS, "value": s}, ["value"]), fill_risk, fill, B),
        Tool("browser_select", "Choose an option in a drop-down by its visible label.",
             _obj({**TARGET_PROPS, "option": s}, ["option"]), lambda a: Risk.CONTROL, select, B),
        Tool("browser_press", "Press a key (e.g. Enter, Tab, Escape), optionally in a specific element.",
             _obj({**TARGET_PROPS, "key": s}, ["key"]), press_risk, press, B),
        Tool("browser_back", "Go back to the previous page.", _obj({"tab": s}, []), lambda a: Risk.EXECUTE_SAFE, back, B),
        Tool("browser_close_tab", "Close a tab.", _obj({"tab": s}, ["tab"]), lambda a: Risk.EXECUTE_SAFE, close, B),
        Tool("browser_screenshot", "Screenshot a tab (kept locally).", _obj({"tab": s, "full_page": {"type": "boolean"}}, []), lambda a: Risk.READ, shot, B),
        Tool("browser_upload", "Attach a local file to a page's file input. Always needs approval: it sends a private file to a website once submitted.",
             _obj({**TARGET_PROPS, "path": s}, ["path"]), lambda a: Risk.EXTERNAL, upload, B),
    ]
    return {t.name: t for t in tools}
