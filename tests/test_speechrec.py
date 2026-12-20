"""Caribbean voice recordings: nothing without consent, a guardian for under-18s, recordings kept locally with the
consent, exports only of speakers who agreed to sharing (and never their names), and deleting a speaker deletes all."""

from __future__ import annotations

import base64
import csv
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from atlas.server import create_app

H = {"x-atlas-client": "1"}
AUDIO = base64.b64encode(b"\x1aE\xdf\xa3" + b"\x00" * 4000).decode()  # a WebM-looking blob


@pytest.fixture()
def c(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as client:
        yield client


def consent(c, **kw):
    body = {"signature": "Marcia Brown", "label": "Speaker 1", "variety": "Jamaican (Patois)", "place": "Mandeville",
            "age": "30-44", "agree": True, "share": False, **kw}
    return c.post("/api/speech/speakers", headers=H, json=body)


def test_no_recording_without_consent(c):
    info = c.get("/api/speech").json()
    assert "Nothing is uploaded" in info["consent"] and len(info["prompts"]) == 15 and "Bajan" in info["varieties"]
    assert "Nothing is recorded without consent" in consent(c, agree=False).json()["detail"]
    assert "signature" in consent(c, signature=" ").json()["detail"]
    assert "parent or guardian" in consent(c, age="under 18").json()["detail"]
    assert consent(c, age="under 18", guardian="Paul Brown").status_code == 200
    assert c.post("/api/speech/speakers/0123456789ab/recordings", headers=H,
                  json={"prompt": "p01", "mime": "audio/webm", "data": AUDIO}).status_code == 404


def test_record_play_export_and_delete(c, tmp_path):
    a = consent(c, share=True).json()
    b = consent(c, label="Speaker 2", variety="Trinidadian", share=False).json()
    for sid in (a["id"], b["id"]):
        r = c.post(f"/api/speech/speakers/{sid}/recordings", headers=H,
                   json={"prompt": "p10", "mime": "audio/webm;codecs=opus", "data": AUDIO, "said": "Wi a go a di market", "seconds": 2.4})
        assert r.status_code == 200, r.text
    assert c.post(f"/api/speech/speakers/{a['id']}/recordings", headers=H,
                  json={"prompt": "p10", "mime": "video/mp4", "data": AUDIO}).status_code == 400
    assert c.get(f"/api/speech/speakers/{a['id']}/recordings/p10").content.startswith(b"\x1aE\xdf\xa3")
    d = c.get(f"/api/speech/speakers/{a['id']}").json()
    assert d["recordings"]["p10"]["said"] == "Wi a go a di market" and "signature" not in d["consent"]
    stored = (tmp_path / "data" / "speech" / a["id"] / "speaker.json").read_text()
    assert "Marcia Brown" in stored  # the signed consent stays with the recordings, on this computer
    z = zipfile.ZipFile(io.BytesIO(c.get("/api/speech/export").content))
    names = z.namelist()
    assert f"audio/{a['id']}/p10.webm" in names and not any(b["id"] in n for n in names)  # only the speaker who agreed
    rows = list(csv.DictReader(io.StringIO(z.read("metadata.csv").decode())))
    assert [r["variety"] for r in rows] == ["Jamaican (Patois)"] and "Marcia" not in z.read("metadata.csv").decode()
    assert "CONSENT.txt" in names
    assert c.post(f"/api/speech/speakers/{a['id']}/delete", headers=H).status_code == 200
    assert not (tmp_path / "data" / "speech" / a["id"]).exists()
    assert [s["id"] for s in c.get("/api/speech").json()["speakers"]] == [b["id"]]
    assert c.post("/api/speech/speakers", json={}).status_code == 403  # only from Atlas's own window
    log = [e["action"] for e in c.get("/api/activity").json()]
    assert {"speech.consent", "speech.exported", "speech.deleted"} <= set(log)
