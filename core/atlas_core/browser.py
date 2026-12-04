"""Browser automation (Playwright, Chromium) in profiles that are separate from the user's own browser.

- Each named session is its own browser context: cookies and storage never mix between
  sessions, and none of them touch the user's everyday browser profile. A session's
  cookies are saved to the assistant's data folder so a sign-in survives restarts.
- Network policy: only http(s). Requests to localhost, private networks and link-local
  addresses are refused (so a web page can't make the browser attack this assistant's own
  API or the LAN) unless ASSISTANT_BROWSER_ALLOW_LOCAL is on.
- Every page read is wrapped as untrusted content and scanned for injected instructions.
- Every action is followed by an observation: URL, title, structure changes, new tabs,
  downloads and JavaScript dialogs are reported. Form fields are read back after filling.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import re
import socket
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from .config import Settings


class BrowserError(Exception):
    pass


BLOCKED_SCHEMES_MSG = "Only http and https pages can be opened."
SEARCH_URLS = {
    "duckduckgo": "https://html.duckduckgo.com/html/?q={q}",
    "bing": "https://www.bing.com/search?q={q}",
    "google": "https://www.google.com/search?q={q}",
}


@dataclass
class Tab:
    id: str
    session: str
    page: Any
    events: list[str] = field(default_factory=list)
    pending: set = field(default_factory=set)  # downloads still being written


class NetworkPolicy:
    def __init__(self, allow_local: bool):
        self.allow_local = allow_local
        self._cache: dict[str, bool] = {}

    def _host_is_local(self, host: str) -> bool:
        host = host.strip("[]").lower()
        if host in self._cache:
            return self._cache[host]
        local = host in ("localhost", "localhost.localdomain") or host.endswith(".localhost")
        if not local:
            try:
                addrs = [ipaddress.ip_address(host)]
            except ValueError:
                try:
                    addrs = [ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(host, None)]
                except (socket.gaierror, UnicodeError, OSError):
                    addrs = []  # unresolvable: let the browser fail normally
            local = any(a.is_loopback or a.is_private or a.is_link_local or a.is_reserved or a.is_unspecified for a in addrs)
        self._cache[host] = local
        return local

    def check(self, url: str) -> str | None:
        """Return a reason the URL is refused, or None if allowed."""
        p = urlparse(url)
        if p.scheme in ("data", "blob", "about"):
            return None  # in-page resources created by the page itself
        if p.scheme not in ("http", "https"):
            return BLOCKED_SCHEMES_MSG
        if not self.allow_local and p.hostname and self._host_is_local(p.hostname):
            return f"{p.hostname} is a local or private address; the browser may not reach it (set ASSISTANT_BROWSER_ALLOW_LOCAL=on to allow)."
        return None


class BrowserManager:
    def __init__(self, settings: Settings, headless: bool | None = None):
        self.s = settings
        self.headless = settings.browser_headless if headless is None else headless
        self.policy = NetworkPolicy(settings.browser_allow_local)
        self.profile_dir = settings.data_dir / "browser"
        self.downloads_dir = settings.workspace / "downloads"
        self.screens_dir = settings.data_dir / "screens"
        self._pw = None
        self._browser = None
        self._contexts: dict[str, Any] = {}
        self.tabs: dict[str, Tab] = {}
        self._lock = asyncio.Lock()
        self.blocked: list[str] = []
        self.engine_name: str | None = None

    # ------------------------------------------------------------------ lifecycle
    async def _ensure(self):
        if self._browser is None:
            try:
                from playwright.async_api import async_playwright
            except ImportError as exc:
                raise BrowserError("Playwright is not installed (pip install playwright && playwright install chromium).") from exc
            self._pw = await async_playwright().start()
            errors = []
            # Playwright's own Chromium first; then the Edge or Chrome already on the computer,
            # so the packaged Windows app works without downloading a browser.
            for channel in (None, "msedge", "chrome"):
                try:
                    kw = {"channel": channel} if channel else {}
                    self._browser = await self._pw.chromium.launch(headless=self.headless, **kw)
                    self.engine_name = channel or "chromium"
                    break
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{channel or 'chromium'}: {str(exc).splitlines()[0]}")
            if self._browser is None:
                await self._pw.stop()
                self._pw = None
                raise BrowserError("Could not start a browser (" + "; ".join(errors)[:400] + "). Run `playwright install chromium`.")
        return self._browser

    def _state_file(self, session: str) -> Path:
        return self.profile_dir / f"{session}.json"

    async def _context(self, session: str):
        if not re.fullmatch(r"[a-z0-9_-]{1,32}", session):
            raise BrowserError("Session names use lowercase letters, digits, - and _ (max 32).")
        if session in self._contexts:
            return self._contexts[session]
        browser = await self._ensure()
        state = self._state_file(session)
        ctx = await browser.new_context(accept_downloads=True, storage_state=str(state) if state.exists() else None)

        async def guard(route):
            reason = self.policy.check(route.request.url)
            if reason:
                self.blocked.append(f"{route.request.url[:120]}: {reason}")
                del self.blocked[:-50]
                await route.abort("blockedbyclient")
            else:
                await route.continue_()

        await ctx.route("**/*", guard)
        ctx.on("page", lambda page: self._adopt(session, page))
        self._contexts[session] = ctx
        return ctx

    def _adopt(self, session: str, page) -> Tab:
        for t in self.tabs.values():
            if t.page is page:
                return t
        tab = Tab(uuid.uuid4().hex[:8], session, page)
        self.tabs[tab.id] = tab

        async def on_dialog(d):
            tab.events.append(f"JavaScript {d.type} dialog: {d.message[:200]!r} (dismissed)")
            await d.dismiss()

        async def on_download(dl):
            self.downloads_dir.mkdir(parents=True, exist_ok=True)
            name = Path(dl.suggested_filename).name or "download"
            dest = _unique(self.downloads_dir / name)
            try:
                await dl.save_as(str(dest))
                tab.events.append(f"DOWNLOADED {dest} ({dest.stat().st_size} bytes)")
            except Exception as exc:  # noqa: BLE001
                tab.events.append(f"download failed: {exc}")

        page.on("dialog", lambda d: asyncio.ensure_future(on_dialog(d)))
        def start_download(dl):
            task = asyncio.ensure_future(on_download(dl))
            tab.pending.add(task)
            task.add_done_callback(tab.pending.discard)

        page.on("download", start_download)
        page.on("close", lambda _p: self.tabs.pop(tab.id, None))
        return tab

    async def save_sessions(self) -> None:
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        for name, ctx in self._contexts.items():
            try:
                await ctx.storage_state(path=str(self._state_file(name)))
            except Exception:  # noqa: BLE001
                pass

    async def close(self) -> None:
        await self.save_sessions()
        for ctx in list(self._contexts.values()):
            try:
                await ctx.close()
            except Exception:  # noqa: BLE001
                pass
        self._contexts.clear()
        self.tabs.clear()
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._pw:
            await self._pw.stop()
            self._pw = None

    def status(self) -> dict[str, Any]:
        return {"running": self._browser is not None, "headless": self.headless, "sessions": sorted(self._contexts),
                "tabs": [{"id": t.id, "session": t.session, "url": t.page.url} for t in self.tabs.values()],
                "allow_local": self.policy.allow_local, "recently_blocked": self.blocked[-10:], "engine": self.engine_name}

    # ------------------------------------------------------------------ observation
    def tab(self, tab_id: str | None) -> Tab:
        if tab_id:
            t = self.tabs.get(tab_id)
            if not t:
                raise BrowserError(f"No open tab {tab_id}. Open tabs: {', '.join(self.tabs) or 'none'}.")
            return t
        if not self.tabs:
            raise BrowserError("No tab is open. Use browser_open first.")
        return list(self.tabs.values())[-1]

    async def _fingerprint(self, tab: Tab) -> dict[str, Any]:
        page = tab.page
        try:
            snap = await page.locator("body").aria_snapshot(timeout=5000)
        except Exception:  # noqa: BLE001
            snap = ""
        try:
            title = await page.title()
        except Exception:  # noqa: BLE001
            title = ""
        return {"url": page.url, "title": title, "hash": hashlib.sha256(snap.encode()).hexdigest(), "tabs": set(self.tabs), "snap": snap}

    async def _observe_after(self, tab: Tab, before: dict[str, Any], settle: float = 1.0) -> list[str]:
        try:
            await tab.page.wait_for_load_state("domcontentloaded", timeout=8000)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(settle)
        if tab.pending:  # a download started: report it once it is on disk, not before
            await asyncio.wait(set(tab.pending), timeout=30)
        if tab.page.is_closed():
            return ["the tab closed"]
        after = await self._fingerprint(tab)
        changes = []
        if after["url"] != before["url"]:
            changes.append(f"navigated to {after['url']}")
        if after["title"] != before["title"]:
            changes.append(f"title is now {after['title']!r}")
        if after["hash"] != before["hash"] and after["url"] == before["url"]:
            added = [l.strip() for l in after["snap"].splitlines() if l not in set(before["snap"].splitlines())]
            changes.append("page content changed" + (": " + "; ".join(added[:6]) if added else ""))
        for tid in after["tabs"] - before["tabs"]:
            changes.append(f"NEW TAB {tid}: {self.tabs[tid].page.url}")
        changes += tab.events
        tab.events = []
        return changes

    # ------------------------------------------------------------------ actions
    async def open(self, url: str, session: str = "default", new_tab: bool = False) -> dict[str, Any]:
        if not re.match(r"^[a-z][a-z0-9+.-]*:", url):
            url = "https://" + url
        reason = self.policy.check(url)
        if reason:
            raise BrowserError(reason)
        async with self._lock:
            ctx = await self._context(session)
            existing = [t for t in self.tabs.values() if t.session == session]
            if new_tab or not existing:
                page = await ctx.new_page()
                tab = self._adopt(session, page)
            else:
                tab = existing[-1]
        started = time.monotonic()
        try:
            resp = await tab.page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception as exc:  # noqa: BLE001
            msg = str(exc).splitlines()[0]
            if "ERR_BLOCKED_BY_CLIENT" in msg:
                msg = "the address was blocked by the network policy"
            raise BrowserError(f"Could not open {url}: {msg}") from exc
        status = resp.status if resp else None
        return {"tab": tab.id, "url": tab.page.url, "title": await tab.page.title(), "status": status,
                "ms": int((time.monotonic() - started) * 1000), "events": tab.events[:]}

    async def search(self, query: str, engine: str = "duckduckgo", session: str = "default") -> dict[str, Any]:
        tmpl = SEARCH_URLS.get(engine)
        if not tmpl:
            raise BrowserError(f"Unknown search engine {engine!r}; use one of {', '.join(SEARCH_URLS)}.")
        return await self.open(tmpl.format(q=quote_plus(query)), session, new_tab=True)

    async def read(self, tab_id: str | None, mode: str = "structure", max_chars: int = 12000) -> dict[str, Any]:
        tab = self.tab(tab_id)
        page = tab.page
        if mode == "text":
            content = await page.locator("body").inner_text(timeout=10000)
        elif mode == "links":
            links = await page.eval_on_selector_all("a[href]", "els => els.slice(0, 200).map(a => [a.innerText.trim().slice(0, 100), a.href])")
            content = "\n".join(f"- {t or '(no text)'}: {h}" for t, h in links)
        else:
            content = await page.locator("body").aria_snapshot(timeout=10000)
        truncated = len(content) > max_chars
        return {"tab": tab.id, "url": page.url, "title": await page.title(), "content": content[:max_chars], "truncated": truncated}

    def _locator(self, tab: Tab, a: dict[str, Any]):
        page = tab.page
        if a.get("role"):
            loc = page.get_by_role(a["role"], name=a.get("name") or None, exact=bool(a.get("exact")))
        elif a.get("label"):
            loc = page.get_by_label(a["label"], exact=bool(a.get("exact")))
        elif a.get("placeholder"):
            loc = page.get_by_placeholder(a["placeholder"])
        elif a.get("text"):
            loc = page.get_by_text(a["text"], exact=bool(a.get("exact")))
        elif a.get("selector"):
            loc = page.locator(a["selector"])
        else:
            raise BrowserError("Say which element: role (+ name), label, placeholder, text or a CSS selector.")
        return loc

    async def _one(self, tab: Tab, a: dict[str, Any]):
        loc = self._locator(tab, a)
        n = await loc.count()
        if n == 0:
            raise BrowserError("No element on the page matches that description. Read the page again.")
        idx = int(a.get("index", 0))
        if n > 1 and "index" not in a:
            # Prefer the first visible match, but tell the model it was ambiguous.
            for i in range(min(n, 20)):
                if await loc.nth(i).is_visible():
                    return loc.nth(i), f" ({n} elements matched; used match #{i}. Pass index to choose another.)"
        if idx >= n:
            raise BrowserError(f"Only {n} elements match; index {idx} is out of range.")
        return loc.nth(idx), ""

    async def describe(self, tab_id: str | None, a: dict[str, Any]) -> dict[str, Any]:
        """Facts about the target element used by the risk rules (form method, input type, label)."""
        tab = self.tab(tab_id)
        el, _ = await self._one(tab, a)
        return await el.evaluate("""el => {
            const form = el.form || el.closest('form');
            const type = (el.getAttribute('type') || '').toLowerCase();
            return {
              tag: el.tagName.toLowerCase(), type,
              label: (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('name') || '').trim().slice(0, 100),
              href: el.tagName === 'A' ? el.href : null,
              in_form: !!form, form_method: form ? (form.getAttribute('method') || 'get').toLowerCase() : null,
              submits: !!form && (el.tagName === 'BUTTON' ? (type === '' || type === 'submit') : (type === 'submit' || type === 'image')),
              password: type === 'password' || el.autocomplete === 'current-password' || el.autocomplete === 'new-password',
              file: type === 'file',
            };
        }""")

    async def click(self, tab_id: str | None, a: dict[str, Any]) -> dict[str, Any]:
        tab = self.tab(tab_id)
        el, note = await self._one(tab, a)
        before = await self._fingerprint(tab)
        kw = {"timeout": 10000, "button": a.get("button", "left"), "click_count": int(a.get("count", 1))}
        if await el.get_attribute("download", timeout=5000) is not None:
            # A download link: wait for the download to start (slower on some browsers), then for
            # the file to be written, so the result reports the file rather than "no change".
            try:
                async with tab.page.expect_download(timeout=20000):
                    await el.click(**kw)
            except Exception as exc:  # noqa: BLE001 — still report what happened
                tab.events.append(f"download did not start: {exc.__class__.__name__}")
        else:
            await el.click(**kw)
        changes = await self._observe_after(tab, before)
        return {"tab": tab.id, "changes": changes, "note": note, "url": tab.page.url}

    async def fill(self, tab_id: str | None, a: dict[str, Any], value: str) -> dict[str, Any]:
        tab = self.tab(tab_id)
        el, note = await self._one(tab, a)
        await el.fill(value, timeout=10000)
        got = await el.input_value(timeout=5000)
        return {"tab": tab.id, "verified": got == value, "read_back": got if not (await self.describe(tab.id, a)).get("password") else "(hidden)", "note": note}

    async def select(self, tab_id: str | None, a: dict[str, Any], option: str) -> dict[str, Any]:
        tab = self.tab(tab_id)
        el, note = await self._one(tab, a)
        chosen = await el.select_option(label=option, timeout=10000)
        return {"tab": tab.id, "verified": bool(chosen), "selected": chosen, "note": note}

    async def press(self, tab_id: str | None, key: str, a: dict[str, Any] | None = None) -> dict[str, Any]:
        tab = self.tab(tab_id)
        before = await self._fingerprint(tab)
        if a and any(a.get(k) for k in ("role", "label", "placeholder", "text", "selector")):
            el, _ = await self._one(tab, a)
            await el.press(key, timeout=10000)
        else:
            await tab.page.keyboard.press(key)
        return {"tab": tab.id, "changes": await self._observe_after(tab, before)}

    async def upload(self, tab_id: str | None, a: dict[str, Any], path: Path) -> dict[str, Any]:
        tab = self.tab(tab_id)
        el, _ = await self._one(tab, a)
        await el.set_input_files(str(path), timeout=10000)
        names = await el.evaluate("el => Array.from(el.files || []).map(f => f.name)")
        return {"tab": tab.id, "verified": path.name in names, "attached": names}

    async def back(self, tab_id: str | None) -> dict[str, Any]:
        tab = self.tab(tab_id)
        before = await self._fingerprint(tab)
        await tab.page.go_back(timeout=15000)
        return {"tab": tab.id, "changes": await self._observe_after(tab, before, 0.3)}

    async def close_tab(self, tab_id: str) -> dict[str, Any]:
        tab = self.tab(tab_id)
        await tab.page.close()
        return {"closed": tab_id, "verified": tab_id not in self.tabs, "open_tabs": list(self.tabs)}

    async def screenshot(self, tab_id: str | None, full_page: bool = False) -> dict[str, Any]:
        tab = self.tab(tab_id)
        png = await tab.page.screenshot(full_page=full_page)
        self.screens_dir.mkdir(parents=True, exist_ok=True)
        sid = uuid.uuid4().hex
        (self.screens_dir / f"{sid}.png").write_bytes(png)
        return {"tab": tab.id, "screenshot_id": sid, "png": png}


def _unique(p: Path) -> Path:
    if not p.exists():
        return p
    for i in range(1, 1000):
        cand = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not cand.exists():
            return cand
    raise BrowserError("Too many files with that name in downloads.")
