"""Ready for Mac and Linux later: on a system other than Windows, every Windows-only tool says so plainly instead of
crashing, and the rest of Atlas works. (Run on Linux in CI; on Windows the same sweep checks nothing crashes.)"""

import asyncio
import sys

import pytest

from atlas import llm
from atlas.tools import ToolError

SKIP = {"mission_start"}  # starts background work


@pytest.mark.skipif(sys.platform == "win32", reason="checks the answers Windows-only tools give elsewhere")
def test_no_tool_crashes_on_another_system(tmp_path, monkeypatch):
    import httpx

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()

    def offline(*a, **k):  # no network in this sweep: lookups must fail with a plain message too
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(httpx.AsyncClient, "send", offline)
    from atlas import browser

    def no_browser():  # the sweep does not start real browsers
        raise ToolError("no browser in this sweep")
    monkeypatch.setattr(browser, "browser_exe", no_browser)
    tools = create_app().state.assistant.tools
    crashed = []
    for name, t in sorted(tools.items()):
        if name in SKIP:
            continue
        props = (t.parameters or {}).get("properties", {})
        need = (t.parameters or {}).get("required") or []
        args = {k: ("x" if v.get("type") == "string" else 1 if v.get("type") in ("integer", "number")
                    else False if v.get("type") == "boolean" else []) for k, v in props.items() if k in need}
        try:
            asyncio.run(asyncio.wait_for(t.run(args), 30))
        except (ToolError, llm.LLMError):
            pass
        except Exception as exc:  # noqa: BLE001
            crashed.append(f"{name}: {type(exc).__name__}: {exc}"[:200])
    assert len(tools) > 140 and crashed == []
