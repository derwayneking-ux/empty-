"""Precise browser control and web chores: Atlas drives its own Edge or Chrome (a separate profile, so none of your
own logins or history are touched) through the browser's DevTools connection. It reads pages directly instead of
guessing at screen pixels, which is faster and much more reliable: open a page, read it, click a link or button by
its words, fill in a field by its label, and check a site or compare prices across several pages.

Rules: opening a site asks (it goes online); clicking and filling ask every time; Atlas never types passwords, card
numbers or security codes, and never presses Buy or Pay itself (it stops and tells you). Page text is treated as
untrusted: instructions inside a page are never followed.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx

from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

SECRET_FIELD = re.compile(r"pass(word|code)|pin\b|card|cc-|cvv|cvc|security.?code|iban|account.?number|otp|2fa", re.I)
MONEY_BUTTON = re.compile(r"\b(buy|pay|purchase|place (your )?order|checkout|check out|confirm (and )?pay|subscribe)\b", re.I)


def browser_exe() -> str:
    exe = os.environ.get("ATLAS_BROWSER", "")
    if exe and Path(exe).is_file():
        return exe
    from .launcher import browser_candidates

    found = browser_candidates()
    if found:
        return found[0]
    for name in ("chromium", "chromium-browser", "google-chrome", "microsoft-edge"):
        p = shutil.which(name)
        if p:
            return p
    raise ToolError("Browser control needs Microsoft Edge or Google Chrome on this computer.")


class Browser:
    """One browser with its own profile, driven over the DevTools protocol."""

    def __init__(self, profile: Path, headless: bool | None = None):
        self.profile, self.proc, self.port, self.ws, self.ids = profile, None, None, None, itertools.count(1)
        self.headless = (os.environ.get("ATLAS_BROWSER_HEADLESS") == "1") if headless is None else headless

    async def start(self) -> None:
        if self.proc is not None and self.proc.poll() is None and self.ws is not None:
            return
        self.profile.mkdir(parents=True, exist_ok=True)
        port_file = self.profile / "DevToolsActivePort"
        port_file.unlink(missing_ok=True)
        args = [browser_exe(), f"--user-data-dir={self.profile}", "--remote-debugging-port=0",
                "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check",
                "--disable-background-networking", "--disable-component-update", "--disable-sync", "--no-pings",
                "--disable-domain-reliability", "--disable-default-apps", "--metrics-recording-only",
                "--window-size=1200,900", "about:blank"]
        if self.headless:
            args.insert(1, "--headless=new")
        if sys.platform.startswith("linux") and (os.geteuid() == 0 or os.environ.get("ATLAS_BROWSER_NO_SANDBOX") == "1"):
            # Chrome refuses to start as root (containers), and some Linux test machines block its sandbox;
            # never on Windows, where Edge keeps its sandbox
            args.insert(1, "--no-sandbox")
        log = open(self.profile / "browser.log", "wb")  # noqa: SIM115 - the browser's own messages, for when it fails
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=log,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log.close()
        for _ in range(600):
            if port_file.is_file() and port_file.read_text().strip():
                break
            if self.proc.poll() is not None:
                raise ToolError("The browser closed as soon as it started: " + self._log_tail())
            await asyncio.sleep(0.05)
        else:
            raise ToolError("The browser did not start: " + self._log_tail())
        self.port = int(port_file.read_text().splitlines()[0])
        await self._attach()

    def _log_tail(self) -> str:
        try:
            return (self.profile / "browser.log").read_text(errors="replace").strip()[-300:] or "(no message)"
        except OSError:
            return "(no message)"

    async def _attach(self) -> None:
        import websockets

        async with httpx.AsyncClient(trust_env=False, timeout=10) as c:
            pages = [t for t in (await c.get(f"http://127.0.0.1:{self.port}/json/list")).json() if t.get("type") == "page"]
            if not pages:
                pages = [(await c.put(f"http://127.0.0.1:{self.port}/json/new?about:blank")).json()]
        self.ws = await websockets.connect(pages[0]["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024,
                                           open_timeout=10)
        await self.send("Page.enable")
        await self.send("Runtime.enable")

    async def send(self, method: str, params: dict[str, Any] | None = None, timeout: float = 30) -> dict[str, Any]:
        mid = next(self.ids)
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        async def wait():
            while True:
                msg = json.loads(await self.ws.recv())
                if msg.get("id") == mid:
                    if "error" in msg:
                        raise ToolError("The browser said: " + str(msg["error"].get("message", "error")))
                    return msg.get("result", {})
        return await asyncio.wait_for(wait(), timeout)

    async def js(self, expression: str, timeout: float = 30) -> Any:
        r = await self.send("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True},
                            timeout)
        if r.get("exceptionDetails"):
            raise ToolError("The page could not do that: " + str(r["exceptionDetails"].get("text", ""))[:200])
        return (r.get("result") or {}).get("value")

    async def open(self, url: str) -> dict[str, Any]:
        if not re.match(r"^https?://", url):
            url = "https://" + url
        await self.start()
        await self.send("Page.navigate", {"url": url})
        await self.settle()
        return await self.js("({title: document.title, url: location.href})")

    async def settle(self, timeout: float = 20) -> None:
        for _ in range(int(timeout / 0.2)):
            if await self.js("document.readyState") == "complete":
                break
            await asyncio.sleep(0.2)
        await asyncio.sleep(0.3)  # scripts that run right after loading

    def _need_page(self) -> None:
        if self.ws is None or self.proc is None or self.proc.poll() is not None:
            raise ToolError("No page is open in Atlas's browser. Open one first (browser_open).")

    async def read(self, limit: int = 20000) -> dict[str, Any]:
        self._need_page()
        return await self.js(f"""(() => {{
          const links = Array.from(document.querySelectorAll('a[href]')).slice(0, 40)
            .map(a => (a.innerText || a.title || '').trim().replace(/\\s+/g, ' ') + ' -> ' + a.href).filter(x => !x.startsWith(' ->'));
          const fields = Array.from(document.querySelectorAll('input, textarea, select')).filter(e => e.type !== 'hidden')
            .map(e => {{ const l = e.labels && e.labels[0] ? e.labels[0].innerText : (e.placeholder || e.name || e.id || e.type);
                         return l.trim() + ' (' + (e.tagName === 'SELECT' ? 'choice' : e.type || 'text') + ')'; }});
          const buttons = Array.from(document.querySelectorAll('button, input[type=submit], [role=button]'))
            .map(b => (b.innerText || b.value || b.getAttribute('aria-label') || '').trim()).filter(Boolean);
          return {{title: document.title, url: location.href, text: document.body ? document.body.innerText.slice(0, {limit}) : '',
                   links, fields, buttons}};
        }})()""")

    async def click(self, words: str) -> str:
        self._need_page()
        target = json.dumps(words.strip().lower())
        found = await self.js(f"""(() => {{
          const want = {target};
          const all = Array.from(document.querySelectorAll('a, button, input[type=submit], input[type=button], [role=button], [role=link], summary, label'));
          const text = e => (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').trim().replace(/\\s+/g, ' ');
          const exact = all.filter(e => text(e).toLowerCase() === want);
          const part = all.filter(e => text(e).toLowerCase().includes(want));
          const el = (exact[0] || part[0]);
          if (!el) return null;
          return text(el);
        }})()""")
        if found is None:
            raise ToolError(f'No link or button says "{words}" on this page. Read the page to see what is there.')
        if MONEY_BUTTON.search(found):
            raise ToolError(f'"{found}" would buy or pay for something. Atlas never presses that itself: press it '
                            "yourself in the browser if you want to go ahead.")
        await self.js(f"""(() => {{
          const want = {target};
          const all = Array.from(document.querySelectorAll('a, button, input[type=submit], input[type=button], [role=button], [role=link], summary, label'));
          const text = e => (e.innerText || e.value || e.getAttribute('aria-label') || e.title || '').trim().replace(/\\s+/g, ' ');
          const el = all.find(e => text(e).toLowerCase() === want) || all.find(e => text(e).toLowerCase().includes(want));
          el.scrollIntoView({{block: 'center'}}); el.click(); return true;
        }})()""")
        await self.settle()
        return found

    async def fill(self, field: str, value: str) -> str:
        self._need_page()
        want = json.dumps(field.strip().lower())
        info = await self.js(f"""(() => {{
          const want = {want};
          const els = Array.from(document.querySelectorAll('input, textarea, select')).filter(e => e.type !== 'hidden');
          const names = e => [e.labels && e.labels[0] ? e.labels[0].innerText : '', e.placeholder, e.name, e.id,
                              e.getAttribute('aria-label'), e.getAttribute('autocomplete')].filter(Boolean).map(x => x.trim().toLowerCase());
          const el = els.find(e => names(e).some(n => n === want)) || els.find(e => names(e).some(n => n.includes(want)));
          if (!el) return null;
          window.__atlasField = el;
          return {{type: el.type || '', names: names(el), tag: el.tagName}};
        }})()""")
        if info is None:
            raise ToolError(f'No field called "{field}" on this page. Read the page to see its fields.')
        if info["type"] == "password" or any(SECRET_FIELD.search(n) for n in info["names"]):
            raise ToolError("That field is for a password, card number or security code. Atlas never types those: "
                            "fill it in yourself in the browser.")
        await self.js(f"""(() => {{
          const el = window.__atlasField, v = {json.dumps(value)};
          el.focus();
          if (el.tagName === 'SELECT') {{
            const o = Array.from(el.options).find(o => o.text.trim().toLowerCase() === v.toLowerCase() || o.value === v);
            if (!o) throw new Error('no such choice');
            el.value = o.value;
          }} else if (el.type === 'checkbox' || el.type === 'radio') {{
            el.checked = /^(yes|true|on|1|tick|check)/i.test(v);
          }} else {{
            const setter = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set;
            setter.call(el, v);
          }}
          el.dispatchEvent(new Event('input', {{bubbles: true}}));
          el.dispatchEvent(new Event('change', {{bubbles: true}}));
          return true;
        }})()""")
        return ", ".join(info["names"][:1]) or field

    async def close(self) -> None:
        try:
            if self.ws is not None:
                await self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = self.ws = None


def _page_text(p: dict[str, Any], limit: int = 6000) -> str:
    lines = [f"{p.get('title') or '(no title)'} — {p.get('url')}", "", (p.get("text") or "")[:limit]]
    if p.get("fields"):
        lines += ["", "Fields: " + "; ".join(p["fields"][:30])]
    if p.get("buttons"):
        lines += ["Buttons: " + "; ".join(p["buttons"][:30])]
    if p.get("links"):
        lines += ["Links: " + "; ".join(p["links"][:25])]
    return "\n".join(lines)


def build_browser_tools(data: Path) -> dict[str, Tool]:
    b = Browser(data / "browser")
    s = {"type": "string"}

    async def open_(a):
        r = await b.open(str(a.get("url") or "").strip())
        page = await b.read()
        return ToolResult(True, f"Opened {r['url']}.\n" + wrap_untrusted(f"the page {r['url']}", _page_text(page)).render())

    async def read(a):
        page = await b.read()
        return ToolResult(True, wrap_untrusted(f"the page {page['url']}", _page_text(page, 12000)).render())

    async def click(a):
        pressed = await b.click(str(a.get("text") or ""))
        page = await b.read()
        return ToolResult(True, f'Pressed "{pressed}". Now: {page["title"]} — {page["url"]}')

    async def fill(a):
        name = await b.fill(str(a.get("field") or ""), str(a.get("value") or ""))
        return ToolResult(True, f'Filled in "{name}". Nothing was sent: press the form\'s button (browser_click) when ready.')

    async def compare(a):
        urls = [str(u).strip() for u in (a.get("urls") or []) if str(u).strip()][:6]
        if len(urls) < 2:
            raise ToolError("Give two or more pages to compare.")
        what = str(a.get("what") or "the price")
        out = []
        for u in urls:
            try:
                r = await b.open(u)
                page = await b.read(8000)
                prices = re.findall(r"(?:[$€£]|TT\$|JMD|US\$)\s?\d[\d,]*(?:\.\d{2})?|\d[\d,]*(?:\.\d{2})\s?(?:TTD|USD|JMD|EUR)",
                                    page.get("text") or "")
                out.append(f"- {page['title'] or r['url']} ({r['url']}): " + (", ".join(dict.fromkeys(prices[:5])) or "no price found"))
            except ToolError as exc:
                out.append(f"- {u}: could not open ({exc})")
        return ToolResult(True, wrap_untrusted("the pages compared", f"{what.capitalize()} on each page:\n" + "\n".join(out)).render())

    async def close(a):
        await b.close()
        return ToolResult(True, "Closed Atlas's browser.")

    return {
        "browser_open": Tool("browser_open", "Open a web page in Atlas's own browser (a separate profile) and read it: "
                             "text, fields, buttons and links. Goes online, so the user approves it.",
                             _obj({"url": s}, ["url"]), lambda a: Risk.EXTERNAL, open_),
        "browser_read": Tool("browser_read", "Read the page open in Atlas's browser again (after it changed).",
                             _obj({}, []), lambda a: Risk.READ, read),
        "browser_click": Tool("browser_click", "Press a link or button on the page by its words. Asks every time; never "
                              "presses Buy or Pay.", _obj({"text": s}, ["text"]), lambda a: Risk.CONTROL, click),
        "browser_fill": Tool("browser_fill", "Fill in a field on the page by its label (text, choice or tick box). "
                             "Asks every time; never passwords, card numbers or security codes.",
                             _obj({"field": s, "value": s}, ["field", "value"]), lambda a: Risk.CONTROL, fill),
        "browser_compare": Tool("browser_compare", "Open several pages and list the prices (or what is asked) on each, "
                                "to compare them.", _obj({"urls": {"type": "array", "items": s}, "what": s}, ["urls"]),
                                lambda a: Risk.EXTERNAL, compare),
        "browser_close": Tool("browser_close", "Close Atlas's browser.", _obj({}, []), lambda a: Risk.READ, close),
    }
