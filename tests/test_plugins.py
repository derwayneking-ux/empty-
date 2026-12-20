"""The plugin folder: off until approved, approved for that exact file only, out of the AI's reach."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from atlas.tools import ToolError

H = {"x-atlas-client": "1"}
PLUGIN = '''
TOOLS = [{"name": "greet", "description": "Say hello.", "risk": "read",
          "parameters": {"type": "object", "properties": {"who": {"type": "string"}}, "required": ["who"]},
          "run": lambda a: f"Hello, {a['who']}!"},
         {"name": "shout", "description": "No risk said.", "run": lambda a: "HEY"}]
'''


def test_a_plugin_from_new_to_on_to_changed(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "data" / "plugins").mkdir(parents=True)
    (tmp_path / "data" / "plugins" / "hello.py").write_text(PLUGIN)
    app = create_app()
    tools = app.state.assistant.tools
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert "plugin_hello_greet" not in tools  # new: off until approved
        assert c.get("/api/plugins").json()["plugins"][0]["state"] == "new"
        assert c.post("/api/plugins/hello/approve").status_code == 403  # only the window (with its header)
        r = c.post("/api/plugins/hello/approve", headers=H).json()
        assert r["plugins"][0]["state"] == "on" and r["problems"] == []
        assert asyncio.run(tools["plugin_hello_greet"].run({"who": "Ana"})).output == "Hello, Ana!"
        assert tools["plugin_hello_greet"].risk({}).value == "read"
        assert tools["plugin_hello_shout"].risk({}).value == "execute"  # no risk given: asks every time
        (tmp_path / "data" / "plugins" / "hello.py").write_text(PLUGIN + "\n# changed\n")
        assert c.get("/api/plugins").json()["plugins"][0]["state"] == "changed"
        c.post("/api/plugins/hello/off", headers=H)
        assert "plugin_hello_greet" not in tools
    # after a restart, a changed file is not loaded
    assert "plugin_hello_greet" not in create_app().state.assistant.tools


def test_the_ai_cannot_write_a_plugin(tmp_path, monkeypatch):
    from atlas import builtin

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    with pytest.raises(ToolError):
        builtin.inside("../data/plugins/evil.py")
