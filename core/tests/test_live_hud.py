"""Live HUD backend: telemetry, creations (sandboxed, self-contained HTML) and task reports."""

import json

import pytest
from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.creations import CreationError, extract_html
from atlas_core.providers import ScriptedProvider
from atlas_core.providers.base import LLMResponse

H = {"x-atlas-client": "1"}
GAME = "Sure!\n```html\n<!-- title: Neon Snake -->\n<!doctype html><html><body><canvas></canvas><script>1</script></body></html>\n```\nEnjoy."


@pytest.fixture
def make(tmp_path):
    def _make(provider=None):
        s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "ws")})
        return create_app(s, provider=provider or ScriptedProvider()), tmp_path
    return _make


def r(text):
    return LLMResponse(content=text, tool_calls=[], model="m", provider="scripted")


def test_telemetry(make):
    app, _ = make()
    with TestClient(app) as c:
        c.get("/api/telemetry")
        t = c.get("/api/telemetry").json()
    assert 0 <= t["cpu_percent"] <= 100 and t["memory_total_gb"] > 0 and t["processes"] > 0
    assert t["net_rx_bps"] is not None and isinstance(t["cpu_cores"], list)


def test_extract_html():
    assert extract_html(GAME).startswith("<!-- title: Neon Snake -->") and extract_html(GAME).endswith("</html>")
    with pytest.raises(CreationError):
        extract_html("I can't do that")


def test_make_view_edit_delete_creation(make):
    p = ScriptedProvider([r(GAME), r(GAME.replace("Neon Snake", "Neon Snake II"))])
    app, tmp = make(p)
    with TestClient(app) as c:
        assert c.post("/api/creations", json={"prompt": "make a snake game"}).status_code == 403  # needs the app header
        item = c.post("/api/creations", json={"prompt": "make a snake game"}, headers=H).json()
        assert item["title"] == "Neon Snake" and item["id"].startswith("neon-snake-")
        assert p.calls[-1]["messages"][0]["content"].startswith("You are CREATOR")
        v = c.get(f"/api/creations/{item['id']}/view")
        assert v.status_code == 200 and "<canvas>" in v.text
        csp = v.headers["content-security-policy"]
        assert csp.startswith("sandbox allow-scripts") and "connect-src 'none'" in csp and "allow-same-origin" not in csp
        edited = c.post("/api/creations", json={"prompt": "make it faster", "base_id": item["id"]}, headers=H).json()
        assert edited["id"] == item["id"] and edited["title"] == "Neon Snake II" and edited["changes"] == ["make it faster"]
        assert "<canvas>" in p.calls[-1]["messages"][1]["content"]  # the current file was sent for the edit
        assert [i["id"] for i in c.get("/api/creations").json()] == [item["id"]]
        assert c.get("/api/creations/../../etc/view").status_code == 404
        assert c.delete(f"/api/creations/{item['id']}", headers=H).json()["ok"]
        assert c.get("/api/creations").json() == []
    assert not (tmp / "ws" / "Creations" / f"{item['id']}.html").exists()


def test_bad_creation_is_reported(make):
    app, _ = make(ScriptedProvider([r("no html here")]))
    with TestClient(app) as c:
        res = c.post("/api/creations", json={"prompt": "make a game"}, headers=H)
    assert res.status_code == 400 and "HTML" in res.json()["detail"]


def test_report_from_finished_run(make):
    import time

    app, _ = make()
    with TestClient(app) as c:
        rid = c.post("/api/runs", json={"objective": "tell me about vr", "mode": "fast", "autonomy": "copilot"}, headers=H).json()["run_id"]
        for _ in range(100):
            if c.get(f"/api/runs/{rid}").json()["status"] in ("completed", "incomplete", "failed"):
                break
            time.sleep(0.05)
        assert c.get(f"/api/reports/{rid}").status_code == 404
        rep = c.post(f"/api/reports/{rid}", headers=H).json()
        assert rep["title"] == "Test report" and [b["kind"] for b in rep["blocks"]] == ["stat", "chart", "note"]
        assert c.get(f"/api/reports/{rid}").json()["blocks"] == rep["blocks"]
        assert c.post("/api/reports/nope", headers=H).status_code == 404


def test_report_blocks_are_cleaned():
    from atlas_core.reports import _clean_block, sources_of

    assert _clean_block({"kind": "chart", "title": "x", "items": [{"label": "a", "value": "x"}]}) is None
    assert _clean_block({"kind": "script", "text": "<b>"}) is None
    assert _clean_block({"kind": "stat", "title": "t", "value": 5})["value"] == "5"
    steps = [{"summary": "browser_open ok", "payload": {"url": "https://example.com/a", "x": "see http://127.0.0.1:8765"}}]
    assert sources_of(steps) == ["https://example.com/a"]
