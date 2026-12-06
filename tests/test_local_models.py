import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from atlas import llm, local_models
from atlas.security import needs_approval
from atlas.tools import ToolError


class FakeOllama:
    def __init__(self):
        self.models = {"llama3.2:latest": 2_019_393_189}
        self.caps = {"llama3.2:latest": ["completion", "tools"]}  # what /api/show says; absent: an older Ollama
        self.calls = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def _send(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                n = int(self.headers.get("content-length") or 0)
                return json.loads(self.rfile.read(n)) if n else {}

            def do_GET(self):
                outer.calls.append(("GET", self.path, None))
                self._send(200, {"models": [{"name": n, "size": sz, "modified_at": "2026-12-01T10:00:00Z",
                                             "details": {"parameter_size": "3.2B", "family": "llama"}}
                                            for n, sz in outer.models.items()]})

            def do_POST(self):
                b = self._body()
                outer.calls.append(("POST", self.path, b))
                if self.path == "/api/show":
                    c = outer.caps.get(b["model"])
                    return self._send(200, {"capabilities": c} if c is not None else {"details": {}})
                if self.path == "/api/chat":
                    return self._send(200, {"message": {"role": "assistant", "content": "A red circle on white."},
                                            "done_reason": "stop"})
                if b["model"] == "nope":
                    return self._send(500, {"error": "pull model manifest: file does not exist"})
                outer.models[b["model"] + ("" if ":" in b["model"] else ":latest")] = 4_700_000_000
                self._send(200, {"status": "success"})

            def do_DELETE(self):
                b = self._body()
                outer.calls.append(("DELETE", self.path, b))
                key = b["model"] + ("" if ":" in b["model"] else ":latest")
                if key not in outer.models:
                    return self._send(404, {"error": "model not found"})
                del outer.models[key]
                self._send(200, {})

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def fake(monkeypatch):
    f = FakeOllama()
    monkeypatch.setitem(llm.PROVIDERS, "ollama", {**llm.PROVIDERS["ollama"],
                                                 "base_url": f"http://127.0.0.1:{f.srv.server_port}/v1"})
    yield f
    f.srv.shutdown()


def test_list_get_and_remove_local_models(fake):
    tools = local_models.build_local_model_tools()
    out = asyncio.run(tools["local_models"].run({})).output
    assert "llama3.2:latest (3.2B parameters, 2.0 GB)" in out and "llava" in out and "llama3.2:" not in out.split("Worth")[1]
    assert "Downloaded llava" in asyncio.run(tools["local_model_get"].run({"name": "llava"})).output
    assert ("POST", "/api/pull", {"model": "llava", "stream": False}) in fake.calls
    assert [m["name"] for m in asyncio.run(local_models.installed())] == ["llama3.2:latest", "llava:latest"]
    assert "Removed llava" in asyncio.run(tools["local_model_remove"].run({"name": "llava"})).output
    with pytest.raises(ToolError, match="not installed"):
        asyncio.run(local_models.remove("llava"))
    with pytest.raises(ToolError, match="could not get nope"):
        asyncio.run(local_models.pull("nope"))


def test_names_are_checked_and_changes_ask(fake):
    for bad in ["", "llama3.2; rm -rf /", "../../etc", "a b", "http://evil/x"]:
        with pytest.raises(ToolError, match="not a model name"):
            asyncio.run(local_models.pull(bad))
    assert not any(c[0] == "POST" for c in fake.calls)
    t = local_models.build_local_model_tools()
    assert needs_approval(t["local_model_get"].risk({})) and needs_approval(t["local_model_remove"].risk({}))
    assert not needs_approval(t["local_models"].risk({}))


def test_ollama_not_running_is_explained(monkeypatch):
    monkeypatch.setitem(llm.PROVIDERS, "ollama", {**llm.PROVIDERS["ollama"], "base_url": "http://127.0.0.1:9/v1"})
    with pytest.raises(ToolError, match="not running"):
        asyncio.run(local_models.installed())


def test_atlas_finds_the_local_model_that_can_see(fake):
    assert asyncio.run(local_models.vision_model()) is None  # llama3.2 cannot
    fake.models["moondream:latest"] = 1_700_000_000
    fake.caps["moondream:latest"] = ["completion", "vision"]
    assert asyncio.run(local_models.vision_model()) == "moondream:latest"
    del fake.models["moondream:latest"]
    fake.models["llava:7b"] = 4_700_000_000  # an older Ollama that does not say: judged by name
    assert asyncio.run(local_models.vision_model()) == "llava:7b"


def test_the_camera_uses_the_local_model_that_can_see(fake, tmp_path, monkeypatch):
    import base64
    import io

    from fastapi.testclient import TestClient
    from PIL import Image

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), "red").save(buf, "PNG")
    pic = {"image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), "question": "What is it?"}
    h = {"x-atlas-client": "1"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        r = c.post("/api/camera/look", json=pic, headers=h)
        assert r.status_code == 502 and "moondream" in r.json()["detail"]  # none can see: says how to get one
        fake.models["moondream:latest"] = 1_700_000_000
        fake.caps["moondream:latest"] = ["completion", "vision"]
        r = c.post("/api/camera/look", json=pic, headers=h)
        assert r.status_code == 200 and r.json()["answer"] == "A red circle on white."
    sent = [b for m, path, b in fake.calls if path == "/api/chat"][-1]
    assert sent["model"] == "moondream:latest" and sent["messages"][-1]["images"]
    assert [m["role"] for m in sent["messages"]] == ["user"]  # the question alone: a system prompt confused a real one


def test_an_empty_answer_from_a_vision_model_is_asked_again(monkeypatch, tmp_path):
    import base64
    import io

    from fastapi.testclient import TestClient
    from PIL import Image

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("OLLAMA_ENABLED", "1")
    for k in ("GROQ_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)

    async def vision():
        return "moondream:latest"

    asked = []

    def answers(seq):
        async def look(provider, key, model, prompt, png, timeout=120.0):
            asked.append(prompt)
            return seq.pop(0)
        return look

    monkeypatch.setattr(local_models, "vision_model", vision)
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), "red").save(buf, "PNG")
    pic = {"image": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), "question": "What colour?"}
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        monkeypatch.setattr(llm, "look", answers(["", "Red."]))  # what moondream did: nothing, the first time
        assert c.post("/api/camera/look", json=pic, headers={"x-atlas-client": "1"}).json()["answer"] == "Red."
        assert asked[1].startswith("Look at the picture carefully") and asked[1].endswith("What colour?")
        monkeypatch.setattr(llm, "look", answers(["", "  "]))
        assert "gave no answer" in c.post("/api/camera/look", json=pic, headers={"x-atlas-client": "1"}).json()["answer"]
