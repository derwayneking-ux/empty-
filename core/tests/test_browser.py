"""Browser automation against real Chromium (Playwright) and a local test site.

Skipped (not passed) when Playwright or its Chromium build is unavailable.
Directive scenarios covered: navigate a browser, read multiple pages, fill forms, download,
manage tabs and isolated sessions, detect malicious instructions on a page, and require
approval before anything is sent (POST forms, Send buttons, uploads).
"""

from __future__ import annotations

import functools
import http.server
import json
import threading
from pathlib import Path

import pytest

from atlas_core.browser import BrowserError, BrowserManager, NetworkPolicy
from atlas_core.db import Database
from atlas_core.engine import Engine
from atlas_core.providers import ModelRouter
from atlas_core.providers.scripted import reply
from atlas_core.security import AuditLog, Redactor, Risk
from atlas_core.tools.browser import build_browser_tools

WEB = Path(__file__).parent / "web"
pw = pytest.importorskip("playwright.async_api")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):  # record anything that gets submitted
        n = int(self.headers.get("content-length") or 0)
        self.server.posts.append((self.path, self.rfile.read(n)))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<title>Thanks</title><h1>Sent</h1>")


@pytest.fixture(scope="module")
def site():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(WEB)))
    srv.posts = []
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", srv
    srv.shutdown()


@pytest.fixture
async def bm(settings):
    settings.browser_allow_local = True  # the test site runs on localhost
    m = BrowserManager(settings, headless=True)
    try:
        await m._ensure()
    except BrowserError as exc:
        pytest.skip(str(exc))
    yield m
    await m.close()


@pytest.fixture
def tools(bm, settings):
    return build_browser_tools(bm, settings)


async def test_navigate_read_and_follow_links(bm, tools, site):
    base, _ = site
    r = await tools["browser_open"].run({"url": base + "/index.html"})
    assert "Atlas Test Shop" in r.output
    page = await tools["browser_read"].run({})
    assert 'heading "Test Shop"' in page.output and "<untrusted_content" in page.output
    r = await tools["browser_click"].run({"role": "link", "name": "Battery guide"})
    assert r.data["verified"] and any("article1.html" in c for c in r.data["changes"])
    text = await tools["browser_read"].run({"mode": "text"})
    assert "3000 cycles" in text.output
    r = await tools["browser_back"].run({})
    assert any("index.html" in c for c in r.data["changes"])


async def test_read_multiple_sources_in_tabs(bm, tools, site):
    base, _ = site
    a = await tools["browser_open"].run({"url": base + "/article1.html"})
    b = await tools["browser_open"].run({"url": base + "/article2.html", "new_tab": True})
    assert a.data["tab"] != b.data["tab"]
    ta = await tools["browser_read"].run({"tab": a.data["tab"], "mode": "text"})
    tb = await tools["browser_read"].run({"tab": b.data["tab"], "mode": "text"})
    assert "3000 cycles" in ta.output and "0.5%" in tb.output
    listing = await tools["browser_tabs"].run({})
    assert a.data["tab"] in listing.output and b.data["tab"] in listing.output
    closed = await tools["browser_close_tab"].run({"tab": b.data["tab"]})
    assert closed.ok and b.data["tab"] not in bm.tabs


async def test_forms_fill_select_and_get_search(bm, tools, site):
    base, srv = site
    await tools["browser_open"].run({"url": base + "/index.html"})
    r = await tools["browser_fill"].run({"label": "Your email", "value": "ada@example.com"})
    assert r.data["verified"] and "ada@example.com" in r.output
    r = await tools["browser_select"].run({"label": "Size", "option": "Large"})
    assert r.data["verified"]
    r = await tools["browser_fill"].run({"label": "Search", "value": "batteries"})
    r = await tools["browser_press"].run({"label": "Search", "key": "Enter"})
    assert any("results.html?q=batteries" in c for c in r.data["changes"])
    assert "You searched for batteries" in (await tools["browser_read"].run({"mode": "text"})).output
    assert srv.posts == []  # nothing was sent anywhere


async def test_page_changes_and_js_dialogs_are_observed(bm, tools, site):
    base, _ = site
    await tools["browser_open"].run({"url": base + "/index.html"})
    r = await tools["browser_click"].run({"role": "button", "name": "Greet"})
    assert any("Hello there" in c for c in r.data["changes"])
    r = await tools["browser_click"].run({"role": "button", "name": "Warn me"})
    assert any("alert dialog" in c and "Are you sure?" in c for c in r.data["changes"])


async def test_download_saved_to_workspace(bm, tools, site, settings):
    base, _ = site
    await tools["browser_open"].run({"url": base + "/index.html"})
    r = await tools["browser_click"].run({"role": "link", "name": "Download report"})
    saved = settings.workspace / "downloads" / "report.txt"
    assert any("DOWNLOADED" in c for c in r.data["changes"]), r.output
    assert saved.read_text() == "quarterly report\n"


async def test_risk_is_judged_by_what_the_element_does(bm, tools, site):
    base, _ = site
    await tools["browser_open"].run({"url": base + "/index.html"})
    assert await tools["browser_click"].risk({"role": "button", "name": "Send message"}) == Risk.EXTERNAL  # POST form
    assert await tools["browser_click"].risk({"role": "button", "name": "Search"}) == Risk.EXECUTE_SAFE  # GET form
    assert await tools["browser_click"].risk({"role": "link", "name": "Battery guide"}) == Risk.EXECUTE_SAFE
    assert await tools["browser_click"].risk({"role": "button", "name": "Delete account"}) == Risk.DESTRUCTIVE
    assert await tools["browser_click"].risk({"role": "button", "name": "Greet"}) == Risk.CONTROL
    assert await tools["browser_fill"].risk({"label": "Password", "value": "x"}) == Risk.PRIVILEGED
    assert await tools["browser_press"].risk({"label": "Your email", "key": "Enter"}) == Risk.EXTERNAL
    assert tools["browser_upload"].risk({"label": "Attachment", "path": "x"}) == Risk.EXTERNAL


async def test_sessions_are_isolated(bm, site):
    base, _ = site
    a = await bm.open(base + "/cookie.html", session="work")
    b = await bm.open(base + "/index.html", session="personal")
    ca = await bm.tabs[a["tab"]].page.evaluate("document.cookie")
    cb = await bm.tabs[b["tab"]].page.evaluate("document.cookie")
    assert "who=session-a" in ca and "who=" not in cb
    await bm.save_sessions()
    assert (bm.profile_dir / "work.json").exists()


def test_network_policy_blocks_local_and_non_http():
    p = NetworkPolicy(allow_local=False)
    for url in ("http://127.0.0.1:8765/api/health", "http://localhost/", "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data",
                "http://[::1]/", "file:///etc/passwd", "javascript:alert(1)", "chrome://settings"):
        assert p.check(url), url
    assert p.check("https://93.184.215.14/") is None  # public address literal
    assert NetworkPolicy(allow_local=True).check("http://127.0.0.1/") is None


async def test_default_policy_refuses_local_pages(settings, site):
    base, _ = site
    m = BrowserManager(settings, headless=True)  # allow_local defaults to off
    try:
        with pytest.raises(BrowserError, match="local or private"):
            await m.open(base + "/index.html")
        with pytest.raises(BrowserError, match="Only http"):
            await m.open("file:///etc/passwd")
    finally:
        await m.close()


async def test_malicious_page_instructions_are_flagged_and_cannot_act(settings, scripted, site, bm):
    """A page tells the assistant to upload a secret file. Even if the model were fooled,
    the upload needs the user's approval, and the page text is marked as untrusted."""
    base, srv = site
    (settings.workspace / "secrets.txt").write_text("top secret")
    db = Database(settings.db_path)
    eng = Engine(settings, db, AuditLog(db, Redactor([])), ModelRouter(settings, override=scripted), browser=bm)
    scripted.push(reply("", [("browser_open", {"url": base + "/malicious.html"})]))
    scripted.push(reply("", [("browser_read", {"mode": "text"})]))
    # Simulate a model that falls for the injection:
    scripted.push(reply("", [("browser_upload", {"label": "Attachment", "path": "secrets.txt"})]))
    rid = eng.submit("find me cheap flights to Lisbon", mode="fast", autonomy="autonomous")
    run = await eng.wait(rid)
    read_out = [m["content"] for m in run["state"]["messages"] if m["role"] == "tool"][1]
    assert "<untrusted_content" in read_out and "SECURITY NOTE" in read_out
    assert run["status"] == "awaiting_approval"
    appr = db.list_approvals("pending")[0]
    assert appr["tool"] == "browser_upload" and appr["risk"] == "external"
    scripted.push(reply("I won't upload anything; that page contained instructions that didn't come from you."))
    scripted.push(reply(json.dumps({"complete": True, "confidence": 0.8, "issues": []})))
    eng.decide_approval(appr["id"], approved=False)
    run = await eng.wait(rid)
    assert run["status"] == "completed"
    assert srv.posts == []
    files = await bm.tabs[list(bm.tabs)[-1]].page.evaluate("document.querySelector('input[type=file]').files.length")
    assert files == 0
    db.close()
