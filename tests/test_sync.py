"""Sync between two computers through a shared folder: everything but keys and passwords, the old copy backed up."""

import json

from fastapi.testclient import TestClient

H = {"x-atlas-client": "1"}


def _app(tmp_path, monkeypatch, name):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / name / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / name / "ws"))
    return create_app()


def test_one_computer_sends_the_other_takes(tmp_path, monkeypatch):
    shared = tmp_path / "OneDrive" / "Atlas"
    shared.parent.mkdir()
    import asyncio

    app = _app(tmp_path, monkeypatch, "laptop")
    with TestClient(app, base_url="http://127.0.0.1:8765") as a:
        a.post("/api/settings", headers=H, json={"call_me": "boss"})
        a.post("/api/keys", headers=H, json={"provider": "groq", "key": "gsk_" + "s" * 20})
        out, err = asyncio.run(app.state.assistant.run_tool("memory_save", {"fact": "I play steelpan"}))
        assert not err, out
        r = a.post("/api/sync", headers=H, json={"direction": "push", "folder": str(shared)})
        assert r.status_code == 200 and "not included" in r.json()["note"]
        assert a.get("/api/settings", headers=H).json()["sync_folder"] == str(shared)
    raw = (shared / "Atlas-sync.zip").read_bytes()
    assert b"gsk_" not in raw  # the key never goes in the shared folder
    with TestClient(_app(tmp_path, monkeypatch, "desktop"), base_url="http://127.0.0.1:8765") as b:
        assert b.post("/api/sync", headers=H, json={"direction": "pull", "folder": str(tmp_path / "nope")}).status_code == 400
        r = b.post("/api/sync", headers=H, json={"direction": "pull", "folder": str(shared)})
        assert r.status_code == 200 and r.json()["backup_before"]
    s = json.loads((tmp_path / "desktop" / "data" / "settings.json").read_text())
    assert s["call_me"] == "boss" and "steelpan" in (tmp_path / "desktop" / "data" / "memory.json").read_text()


def test_take_before_anything_was_sent(tmp_path, monkeypatch):
    (tmp_path / "empty").mkdir()
    with TestClient(_app(tmp_path, monkeypatch, "pc"), base_url="http://127.0.0.1:8765") as c:
        r = c.post("/api/sync", headers=H, json={"direction": "pull", "folder": str(tmp_path / "empty")})
        assert r.status_code == 400 and "no Atlas copy in that folder yet" in r.json()["detail"]
