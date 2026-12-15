"""Update now with a way back: only GitHub, only the published file (SHA-256), and a helper that puts the old
version back when the new one fails. The helper itself runs for real in the Windows build test."""

import hashlib

import httpx
import pytest

from atlas import updater
from atlas.tools import ToolError

DATA = b"MZ pretend installer"
SHA = hashlib.sha256(DATA).hexdigest()
URL = "https://github.com/derwayneking-ux/empty-/releases/download/v1.2.0/Atlas-Setup-1.2.0.exe"


def _client(files):
    def handler(request):
        body = files.get(str(request.url))
        return httpx.Response(200, content=body) if body is not None else httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_the_fingerprint_comes_from_github_or_a_checksum_file():
    rel = {"assets": [{"name": "Atlas-Setup-1.2.0.exe", "browser_download_url": URL, "digest": f"sha256:{SHA}"}]}
    assert updater.installer_of(rel) == (URL, SHA)
    sums_url = "https://github.com/derwayneking-ux/empty-/releases/download/v1.2.0/SHA256SUMS"
    rel = {"assets": [{"name": "Atlas-Setup-1.2.0.exe", "browser_download_url": URL},
                      {"name": "SHA256SUMS", "browser_download_url": sums_url}]}
    c = _client({sums_url: f"{SHA}  Atlas-Setup-1.2.0.exe\n".encode()})
    assert updater.installer_of(rel, c) == (URL, SHA)
    with pytest.raises(ToolError, match="no fingerprint"):
        updater.installer_of({"assets": [{"name": "Atlas-Setup-1.2.0.exe", "browser_download_url": URL}]})
    with pytest.raises(ToolError, match="not on GitHub"):
        updater.installer_of({"assets": [{"name": "Atlas-Setup-1.2.0.exe", "browser_download_url": "https://evil.example/x.exe",
                                          "digest": f"sha256:{SHA}"}]})
    with pytest.raises(ToolError, match="no Atlas installer"):
        updater.installer_of({"assets": [{"name": "virus.exe", "browser_download_url": URL}]})


def test_only_the_published_file_is_kept(tmp_path):
    dest = tmp_path / "updates" / "Atlas-Setup-1.2.0.exe"
    assert updater.download(URL, SHA, dest, _client({URL: DATA})).read_bytes() == DATA
    bad = tmp_path / "updates" / "other.exe"
    with pytest.raises(ToolError, match="fingerprint differs"):
        updater.download(URL, SHA, bad, _client({URL: b"tampered"}))
    assert not bad.exists() and not bad.with_suffix(".exe.part").exists()
    with pytest.raises(ToolError, match="only downloads its installer from GitHub"):
        updater.download("https://evil.example/x.exe", SHA, bad)


def test_the_helper_installs_checks_and_can_put_the_old_version_back(tmp_path):
    s = updater.helper_script(tmp_path / "new.exe", tmp_path / "it's old.exe", tmp_path / "Atlas.exe", tmp_path,
                              tmp_path / "last.json", "1.2.0")
    assert "'" + str(tmp_path / "it''s old.exe") + "'" in s  # quoted safely
    assert s.index("if ((Install $new) -and (StartAndCheck))") < s.index("if (Install $old)")
    assert "/api/selftest" in s and "rolled_back" in s and "/VERYSILENT" in s


def test_the_result_is_read_back(tmp_path):
    (tmp_path / "updates").mkdir()
    (tmp_path / "updates" / "last.json").write_text('﻿{"ok": false, "rolled_back": true, "version": "1.2.0"}',
                                                    encoding="utf-8")
    assert updater.last_result(tmp_path)["rolled_back"] is True
    assert updater.last_result(tmp_path / "none") is None


def test_only_the_installed_app_updates_itself(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        r = c.post("/api/updates/install", headers={"x-atlas-client": "1"})
        assert r.status_code == 400 and "Only the installed Atlas" in r.json()["detail"]


def test_the_result_folder_exists_before_the_helper_starts(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(updater.subprocess, "Popen", lambda *a, **k: started.append(a))
    result = updater.launch(tmp_path / "new.exe", None, tmp_path / "Atlas.exe", tmp_path / "data", "1.2.0")
    assert result.parent.is_dir() and started  # the helper can write its result and its log there
    script = started[0][0][-1]
    from pathlib import Path
    assert "Start-Transcript" in Path(script).read_text(encoding="utf-8-sig")
