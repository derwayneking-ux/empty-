"""Check for updates: only when asked, newer versions recognised, nothing downloaded, only GitHub links passed on."""

import asyncio

import httpx
import pytest

from atlas import updates
from atlas.tools import ToolError


def _client(status, body=None):
    def handler(request):
        assert request.url.host == "api.github.com" and request.url.path.endswith("/releases/latest")
        return httpx.Response(status, json=body or {})
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_versions_compare_as_numbers():
    vt = updates.version_tuple
    assert vt("v1.10.0") > vt("1.9.9") and vt("1.0") == vt("1.0.0") and vt("v2.0.1-beta") == (2, 0, 1)
    assert vt("") == () and vt("latest") == ()


def test_a_newer_release_is_offered_with_its_installer():
    body = {"tag_name": "v1.2.0", "html_url": "https://github.com/derwayneking-ux/empty-/releases/tag/v1.2.0",
            "published_at": "2026-12-20T10:00:00Z", "body": "Faster answers.",
            "assets": [{"name": "Atlas-Setup-1.2.0.exe",
                        "browser_download_url": "https://github.com/derwayneking-ux/empty-/releases/download/v1.2.0/Atlas-Setup-1.2.0.exe"}]}
    r = asyncio.run(updates.check("1.0.0", _client(200, body)))
    assert r["newer"] and r["latest"] == "1.2.0" and r["installer"].endswith("Atlas-Setup-1.2.0.exe")
    assert r["published"] == "2026-12-20" and r["notes"] == "Faster answers." and "1.2.0 is out" in r["message"]
    same = asyncio.run(updates.check("1.2.0", _client(200, body)))
    assert not same["newer"] and same["message"] == "You have the latest Atlas (1.2.0)."


def test_links_that_are_not_github_are_dropped():
    body = {"tag_name": "v9", "html_url": "https://evil.example/page",
            "assets": [{"name": "Atlas.exe", "browser_download_url": "https://evil.example/Atlas.exe"}]}
    r = asyncio.run(updates.check("1.0.0", _client(200, body)))
    assert r["newer"] and r["installer"] is None and r["page"] is None


def test_no_release_yet_and_errors_are_said_plainly():
    r = asyncio.run(updates.check("1.0.0", _client(404)))
    assert not r["newer"] and r["message"] == "You have Atlas 1.0.0. No newer version has been published yet."
    with pytest.raises(ToolError, match="status 500"):
        asyncio.run(updates.check("1.0.0", _client(500)))

    def down(request):
        raise httpx.ConnectError("no network")
    with pytest.raises(ToolError, match="Could not reach GitHub"):
        asyncio.run(updates.check("1.0.0", httpx.AsyncClient(transport=httpx.MockTransport(down))))


def test_offline_mode_never_checks(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    h = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        c.post("/api/settings", json={"offline": True}, headers=h)
        r = c.get("/api/updates", headers=h)
        assert r.status_code == 409 and "Offline mode" in r.json()["detail"]
