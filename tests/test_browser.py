"""Precise browser control, for real: a real Chromium driven over DevTools against local pages. Opening, reading,
clicking by words, filling by label; never a password or card field; never a Buy or Pay button."""

import asyncio
import glob
import os
import shutil
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from atlas import browser
from atlas.tools import ToolError

EXE = os.environ.get("ATLAS_BROWSER") or next(iter(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome")), "") \
    or shutil.which("google-chrome") or shutil.which("chromium") or ""  # not a snap chromium: it cannot use /tmp
pytestmark = pytest.mark.skipif(not EXE, reason="needs Chrome, Edge or Chromium")

PAGES = {
    "index.html": """<title>Shop</title><h1>Fresh fruit</h1><p>Mangoes TT$25.00 a dozen</p>
      <a href="form.html">Order form</a> <a href="other.html">Other shop</a>""",
    "other.html": "<title>Other shop</title><p>Mangoes now TT$22.50 a dozen, limes TT$5.00</p>",
    "form.html": """<title>Order</title><form onsubmit="event.preventDefault(); document.title='Sent ' +
        document.getElementById('n').value + ' ' + document.getElementById('c').value">
      <label for="n">Your name</label><input id="n">
      <label for="c">Country</label><select id="c"><option>Jamaica</option><option>Trinidad and Tobago</option></select>
      <label for="p">Password</label><input id="p" type="password">
      <label for="k">Card number</label><input id="k" autocomplete="cc-number">
      <button type="submit">Send order</button> <button type="button">Pay now</button></form>""",
}


@pytest.fixture
def site(tmp_path):
    for name, html in PAGES.items():
        (tmp_path / name).write_text(html, encoding="utf-8")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(tmp_path)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_open_read_click_fill_and_the_rules(tmp_path, site, monkeypatch):
    monkeypatch.setenv("ATLAS_BROWSER", EXE)
    monkeypatch.setenv("ATLAS_BROWSER_HEADLESS", "1")
    monkeypatch.setenv("ATLAS_BROWSER_NO_SANDBOX", "1")  # Linux test machines that block Chrome's sandbox (only Linux)
    tools = browser.build_browser_tools(tmp_path / "data")

    async def go():
        try:
            out = (await tools["browser_open"].run({"url": site + "/index.html"})).output
            assert "Mangoes TT$25.00" in out and "Order form ->" in out and "untrusted" in out.lower()
            assert 'Pressed "Order form"' in (await tools["browser_click"].run({"text": "order form"})).output
            page = (await tools["browser_read"].run({})).output
            assert "Your name (text)" in page and "Send order" in page
            await tools["browser_fill"].run({"field": "your name", "value": "Ana"})
            await tools["browser_fill"].run({"field": "Country", "value": "Trinidad and Tobago"})
            for field in ("Password", "card number"):
                with pytest.raises(ToolError, match="never types those"):
                    await tools["browser_fill"].run({"field": field, "value": "1234"})
            with pytest.raises(ToolError, match="never presses that itself"):
                await tools["browser_click"].run({"text": "Pay now"})
            out = (await tools["browser_click"].run({"text": "Send order"})).output
            assert "Sent Ana Trinidad and Tobago" in out  # the form saw exactly what was filled in
            cmp = (await tools["browser_compare"].run({"urls": [site + "/index.html", site + "/other.html"]})).output
            assert "TT$25.00" in cmp and "TT$22.50" in cmp
        finally:
            await tools["browser_close"].run({})

    asyncio.run(go())
    risks = {n: t.risk({}).value for n, t in tools.items()}
    assert risks["browser_open"] == "external" and risks["browser_click"] == "control" and risks["browser_fill"] == "control"
