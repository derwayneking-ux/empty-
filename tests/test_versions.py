"""Version everything, roll back anything: setup changes become versions, the self-test marks good ones, and going
back is itself kept as a version."""

import json

from fastapi.testclient import TestClient

from atlas.versions import Versions

H = {"x-atlas-client": "1"}


def test_versions_good_ones_and_going_back(tmp_path):
    v = Versions(tmp_path)
    (tmp_path / "settings.json").write_text('{"call_me": "boss"}')
    assert v.snapshot("first")["n"] == 1 and v.snapshot("nothing changed") is None
    assert v.mark_good()["n"] == 1  # unchanged: the same version is marked good
    (tmp_path / "settings.json").write_text('{"call_me": "chief"}')
    (tmp_path / "workflows.json").write_text("[]")
    assert v.snapshot("changed")["n"] == 2
    back = v.restore()  # the last good one
    assert back["n"] == 1 and json.loads((tmp_path / "settings.json").read_text())["call_me"] == "boss"
    assert not (tmp_path / "workflows.json").exists()  # it did not exist then
    assert v.all()[0]["n"] == 2  # what was there is still a version (no duplicate), so this can be undone
    (tmp_path / "settings.json").write_text('{"call_me": "sir"}')
    v.restore(1)
    assert v.all()[0]["reason"] == "before going back to version 1"  # an unsaved change is kept first
    v.restore(2)
    assert json.loads((tmp_path / "settings.json").read_text())["call_me"] == "chief"


def test_through_the_app(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/versions/restore", headers=H, json={}).status_code == 400  # nothing good yet
        c.post("/api/settings", headers=H, json={"call_me": "boss"})
        run = c.post("/api/selftest", headers=H).json()
        assert run["passed"] == run["total"]
        assert c.get("/api/versions").json()[0]["good"] is True
        c.post("/api/settings", headers=H, json={"call_me": "chief"})
        assert c.get("/api/settings").json()["call_me"] == "chief"
        r = c.post("/api/versions/restore", headers=H, json={})
        assert r.status_code == 200 and "Restart Atlas" in r.json()["note"]
        assert c.get("/api/settings").json()["call_me"] == "boss"
