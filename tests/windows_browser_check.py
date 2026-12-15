"""A real check on Windows: Atlas drives Microsoft Edge (its own profile) over DevTools: open a page, read it,
fill a field by its label, press a button by its words; never a password field, never Pay.
    python tests/windows_browser_check.py"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from atlas import browser  # noqa: E402
from atlas.tools import ToolError  # noqa: E402

assert sys.platform == "win32", "run this on Windows"
site = Path(tempfile.mkdtemp())
(site / "form.html").write_text("""<title>Order</title><p>Mangoes TT$25.00</p>
<form onsubmit="event.preventDefault(); document.title='Sent ' + document.getElementById('n').value">
<label for="n">Your name</label><input id="n"><label for="p">Password</label><input id="p" type="password">
<button type="submit">Send order</button><button type="button">Pay now</button></form>""", encoding="utf-8")
srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(site)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}/form.html"
os.environ["ATLAS_BROWSER_HEADLESS"] = "1"
print(f"ok   browser: {browser.browser_exe()}")
tools = browser.build_browser_tools(Path(tempfile.mkdtemp()))


async def main() -> int:
    try:
        out = (await tools["browser_open"].run({"url": url})).output
        assert "Mangoes TT$25.00" in out, out
        print("ok   opened and read the page")
        await tools["browser_fill"].run({"field": "your name", "value": "Ana"})
        for bad, kind in ((lambda: tools["browser_fill"].run({"field": "Password", "value": "x"}), "password"),
                          (lambda: tools["browser_click"].run({"text": "Pay now"}), "Pay")):
            try:
                await bad()
                print(f"FAIL the {kind} rule did not hold")
                return 1
            except ToolError:
                print(f"ok   refused: {kind}")
        out = (await tools["browser_click"].run({"text": "Send order"})).output
        assert "Sent Ana" in out, out
        print("ok   filled a field and pressed a button: " + out)
        return 0
    finally:
        await tools["browser_close"].run({})


code = asyncio.run(main())
print("Windows browser control: check passed" if code == 0 else "Windows browser control: FAILED")
sys.exit(code)
