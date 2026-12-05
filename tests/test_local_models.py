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
