"""Ready-made skills for the main apps: a folder in File Explorer, a document in its app, an address in your own
browser, a Spotify search; each asks first."""

import asyncio

import pytest

from atlas import appskills
from atlas.tools import ToolError


def test_the_app_skills(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws" / "Reports").mkdir(parents=True)
    (tmp_path / "ws" / "Reports" / "q3.docx").write_bytes(b"PK")
    (tmp_path / "ws" / "run.exe").write_bytes(b"MZ")
    opened, went = [], []
    t = appskills.build_appskill_tools(opened.append, lambda which, url: went.append((which, url)))
    assert asyncio.run(t["explorer_open"].run({"folder": "Reports"})).output.startswith("Opened")
    asyncio.run(t["document_open"].run({"file": "Reports/q3.docx"}))
    with pytest.raises(ToolError, match="not a document"):
        asyncio.run(t["document_open"].run({"file": "run.exe"}))  # never runs programs this way
    with pytest.raises(ToolError):
        asyncio.run(t["explorer_open"].run({"folder": "../../etc"}))
    asyncio.run(t["browser_go"].run({"url": "https://example.com", "browser": "Chrome"}))
    asyncio.run(t["browser_go"].run({"url": "carnival dates 2027"}))
    asyncio.run(t["spotify_search"].run({"query": "Machel Montano"}))
    assert opened[0].endswith("Reports") and opened[1].endswith("q3.docx") and opened[2] == "spotify:search:Machel%20Montano"
    assert went == [("Chrome", "https://example.com"), ("Edge", "https://www.bing.com/search?q=carnival%20dates%202027")]
    assert {n: tl.risk({}).value for n, tl in t.items()} == {n: "control" for n in t}
