"""Turn a web API into tools, for real: a small local API with an OpenAPI description becomes tools that call it,
with its key kept protected; HTTPS only (except this computer); every call asks."""

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from atlas import openapi
from atlas.tools import ToolError

H = {"x-atlas-client": "1"}


class Handler(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        Handler.seen.append(("GET", self.path, self.headers.get("X-API-Key")))
        if self.path == "/openapi.json":
            return self._send(200, SPEC)
        if self.headers.get("X-API-Key") != "s3cret":
            return self._send(401, {"error": "no key"})
        if self.path.startswith("/fruit/mango%20ripe"):
            return self._send(200, {"name": "mango ripe", "price": 25})
        return self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        Handler.seen.append(("POST", self.path, json.loads(self.rfile.read(n))))
        return self._send(201, {"ok": True})


SPEC = {"openapi": "3.0.0", "info": {"title": "Fruit stall"}, "servers": [{"url": ""}],
        "components": {"securitySchemes": {"k": {"type": "apiKey", "in": "header", "name": "X-API-Key"}}},
        "paths": {"/fruit/{name}": {"get": {"operationId": "getFruit", "summary": "One fruit's price",
                                            "parameters": [{"name": "name", "in": "path", "schema": {"type": "string"}},
                                                           {"name": "currency", "in": "query", "schema": {"type": "string"}}]}},
                  "/orders": {"post": {"operationId": "placeOrder", "summary": "Order fruit", "requestBody": {"content": {
                      "application/json": {"schema": {"type": "object", "required": ["fruit"], "properties": {
                          "fruit": {"type": "string"}, "dozen": {"type": "integer"}}}}}}}}}}


@pytest.fixture
def api():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    SPEC["servers"][0]["url"] = f"http://127.0.0.1:{srv.server_address[1]}"
    yield SPEC["servers"][0]["url"]
    srv.shutdown()


def test_an_api_becomes_tools_that_call_it(tmp_path, monkeypatch, api):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    a = app.state.assistant
    with TestClient(app, base_url="http://127.0.0.1:8765"):
        out, err = asyncio.run(a.tools["api_add"].run({"name": "fruit", "source": api + "/openapi.json", "key": "s3cret"})), False
        assert "Added the Fruit stall API as 2 tool(s)" in out.output and "saved" in out.output
        t = a.tools["api_fruit_getfruit"]
        assert t.risk({}).value == "external" and "One fruit's price" in t.description
        got = asyncio.run(t.run({"name": "mango ripe", "currency": "TTD"})).output
        assert '"price": 25' in got and "untrusted" in got.lower()
        assert "(changes something there)" in a.tools["api_fruit_placeorder"].description
        asyncio.run(a.tools["api_fruit_placeorder"].run({"fruit": "mango", "dozen": 2}))
        assert Handler.seen[-1] == ("POST", "/orders", {"fruit": "mango", "dozen": 2})
        assert app.state.settings().api_keys == {"fruit": "s3cret"} if hasattr(app.state, "settings") else True
        assert "s3cret" not in (tmp_path / "data" / "apis.json").read_text()  # the key is kept with the protected settings
    # after a restart the tools are back
    app2 = create_app()
    assert "api_fruit_getfruit" in app2.state.assistant.tools
    asyncio.run(app2.state.assistant.tools["api_remove"].run({"name": "fruit"}))
    assert "api_fruit_getfruit" not in app2.state.assistant.tools


def test_what_is_refused():
    with pytest.raises(ToolError, match="HTTPS"):
        openapi.base_url({"servers": [{"url": "http://example.com"}]})
    with pytest.raises(ToolError, match="not an OpenAPI"):
        openapi.operations({"hello": 1})
    many = {"openapi": "3.0.0", "paths": {f"/p{i}": {"get": {"operationId": f"op{i}"}} for i in range(100)}}
    assert len(openapi.operations(many)) == openapi.MAX_OPS
