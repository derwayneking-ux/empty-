"""Daily backups, export to a new computer and import, and the to-do list."""

from __future__ import annotations

import base64
import io
import json
import zipfile
from datetime import date

import pytest
from fastapi.testclient import TestClient

from atlas import backup
from atlas.tools import ToolError

H = {"x-atlas-client": "1"}


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    d = tmp_path / "data"
    (d / "missions").mkdir(parents=True)
    (d / "memory.json").write_text(json.dumps([{"id": "a", "fact": "likes teal"}]), encoding="utf-8")
    (d / "missions" / "abc.json").write_text("{}", encoding="utf-8")
    (d / "settings.json").write_text(json.dumps({"assistant_name": "Atlas", "keys": {"groq": "PROTECTED"},
                                                 "mail_password": "PROTECTED"}), encoding="utf-8")
    (d / "activity.log").write_text("log", encoding="utf-8")
    return d


def names(raw: bytes) -> set[str]:
    return set(zipfile.ZipFile(io.BytesIO(raw)).namelist())


def test_a_backup_a_day_kept_for_a_week(dirs):
    for day in range(1, 11):
        backup.daily_backup(date(2026, 12, day))
    kept = sorted(p.name for p in (dirs / "backups").glob("*.zip"))
    assert kept == [f"atlas-2026-12-{d:02d}.zip" for d in range(4, 11)]
    assert backup.daily_backup(date(2026, 12, 10)) is None  # one a day
    inside = names((dirs / "backups" / "atlas-2026-12-10.zip").read_bytes())
    assert {"memory.json", "missions/abc.json", "settings.json"} <= inside and "activity.log" not in inside


def test_export_leaves_the_keys_behind_and_import_keeps_this_computers(dirs):
    raw = backup.make_zip(without_secrets=True)
    s = json.loads(zipfile.ZipFile(io.BytesIO(raw)).read("settings.json"))
    assert "keys" not in s and "mail_password" not in s and s["assistant_name"] == "Atlas"
    # a new computer: different memory and its own key
    (dirs / "memory.json").write_text("[]", encoding="utf-8")
    (dirs / "settings.json").write_text(json.dumps({"assistant_name": "New", "keys": {"openai": "HERE"}}), encoding="utf-8")
    r = backup.import_zip(raw)
    assert json.loads((dirs / "memory.json").read_text(encoding="utf-8"))[0]["fact"] == "likes teal"
    s = json.loads((dirs / "settings.json").read_text(encoding="utf-8"))
    assert s["assistant_name"] == "Atlas" and s["keys"] == {"openai": "HERE"}
    assert (dirs / "backups" / r["backup_before"]).exists()  # what was here, kept


def test_import_takes_only_atlas_files(dirs, tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("atlas-backup.json", "{}")
        z.writestr("memory.json", '[{"id": "x", "fact": "ok"}]')
        z.writestr("../../evil.json", "{}")
        z.writestr("missions/../../x.json", "{}")
        z.writestr("startup.bat", "bad")
        z.writestr("contacts.json", "not json")
    r = backup.import_zip(buf.getvalue())
    assert r["imported"] == ["memory.json"] and set(r["skipped"]) == {
        "../../evil.json", "missions/../../x.json", "startup.bat", "contacts.json"}
    assert not (tmp_path / "evil.json").exists() and not (dirs / "startup.bat").exists()
    for bad in (b"not a zip", _zip_without_marker()):
        with pytest.raises(ToolError, match="not an Atlas export"):
            backup.import_zip(bad)


def _zip_without_marker() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("memory.json", "[]")
    return buf.getvalue()


def test_through_the_app_and_erase(dirs):
    from atlas.server import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        r = c.get("/api/export")
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        assert "attachment" in r.headers["content-disposition"] and "settings.json" in names(r.content)
        assert c.post("/api/backups", headers=H).json()["backups"]
        out = c.post("/api/import", json={"zip": base64.b64encode(r.content).decode()}, headers=H).json()
        assert "memory.json" in out["imported"] and "Restart Atlas" in out["note"]
        assert c.post("/api/import", json={"zip": "bm90IGEgemlwIGF0IGFsbA=="}, headers=H).status_code == 400
        assert c.post("/api/privacy/erase", json={"what": ["backups"]}, headers=H).status_code == 200
        assert not (dirs / "backups").exists()


def test_todos():
    import asyncio

    t = backup.Todos(backup.data_dir() / "todos.json")
    tools = backup.build_todo_tools(t)
    asyncio.run(tools["todo_add"].run({"text": "buy paint"}))
    asyncio.run(tools["todo_add"].run({"text": "call the plumber"}))
    assert asyncio.run(tools["todo_list"].run({})).output == "- buy paint\n- call the plumber"
    assert asyncio.run(tools["todo_done"].run({"item": "plumber"})).output == "Done: call the plumber"
    assert [x["text"] for x in t.open()] == ["buy paint"]
    with pytest.raises(ToolError):
        asyncio.run(tools["todo_done"].run({"item": "plumber"}))
    with pytest.raises(ToolError):
        t.add("   ")
