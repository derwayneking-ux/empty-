"""MCP 2026-07-28 (stateless, no handshake) and the fallback to handshake-era servers, as the official SDKs do it."""

from __future__ import annotations

import asyncio
import json
import sys
import textwrap

import httpx
import pytest

from atlas import mcp
from atlas.mcp import HttpSession, McpError, McpRegistry, StdioSession, header_value, param_header_map

# A modern-only stdio server: answers server/discover, insists on the protocol version in every request's _meta,
# and refuses the old initialize handshake.
MODERN_SERVER = textwrap.dedent('''
    import json, sys
    V = "2026-07-28"
    def send(m):
        sys.stdout.write(json.dumps(m) + "\\n"); sys.stdout.flush()
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m or "method" not in m:
            continue
        method, p = m["method"], m.get("params") or {}
        meta = p.get("_meta") or {}
        if meta.get("io.modelcontextprotocol/protocolVersion") != V or "io.modelcontextprotocol/clientCapabilities" not in meta:
            send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32022, "message": "Unsupported protocol version",
                  "data": {"supported": [V], "requested": meta.get("io.modelcontextprotocol/protocolVersion")}}})
            continue
        if method == "server/discover":
            send({"jsonrpc": "2.0", "id": m["id"], "result": {"supportedVersions": [V], "capabilities": {"tools": {}},
                  "resultType": "complete", "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "modern", "version": "3"}}}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": m["id"], "result": {"resultType": "complete", "tools": [
                  {"name": "echo", "description": "Echo", "inputSchema": {"type": "object"}},
                  {"name": "secret", "description": "Hidden", "inputSchema": {"type": "object"}}]}})
        elif method == "tools/call":
            client = meta.get("io.modelcontextprotocol/clientInfo", {}).get("name")
            send({"jsonrpc": "2.0", "id": m["id"], "result": {"resultType": "complete",
                  "content": [{"type": "text", "text": "echo: " + p["arguments"].get("text", "") + " from " + str(client)}]}})
        else:
            send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "Method not found"}})
''')

# A handshake-era server that ignores methods it does not know (some do): the probe must time out and fall back.
SILENT_LEGACY = textwrap.dedent('''
    import json, sys
    def send(m):
        sys.stdout.write(json.dumps(m) + "\\n"); sys.stdout.flush()
    for line in sys.stdin:
        m = json.loads(line)
        if m.get("method") == "initialize":
            send({"jsonrpc": "2.0", "id": m["id"], "result": {"protocolVersion": m["params"]["protocolVersion"],
                  "capabilities": {}, "serverInfo": {"name": "old", "version": "1"}}})
        elif m.get("method") == "tools/list":
            send({"jsonrpc": "2.0", "id": m["id"], "result": {"tools": [{"name": "ping"}]}})
''')


def run(coro):
    return asyncio.run(coro)


def _script(tmp_path, text, name):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_modern_stdio_server(tmp_path):
    reg = McpRegistry(tmp_path / "servers.json")
    reg.upsert("new", {"command": sys.executable, "args": ["-I", str(_script(tmp_path, MODERN_SERVER, "modern.py"))],
                       "toolFilter": {"exclude": ["secret"]}})

    async def go():
        shown, hidden = await reg.visible_tools("new", fresh=True)
        text, err = await reg.call("new", "echo", {"text": "hi"})
        report = await reg.doctor("new", probe=True)
        return shown, hidden, text, err, report

    shown, hidden, text, err, report = run(go())
    assert [t["name"] for t in shown] == ["echo"] and hidden == 1
    assert (text, err) == ("echo: hi from Atlas", False)
    assert report["ok"]
    connect = next(c for c in report["checks"] if c["check"] == "connect")
    assert "modern 3" in connect["detail"] and "2026-07-28" in connect["detail"]


def test_modern_only_server_with_unknown_versions_is_a_clear_error(tmp_path):
    future = MODERN_SERVER.replace('V = "2026-07-28"', 'V = "2027-03-30"')
    s = StdioSession(sys.executable, ["-I", str(_script(tmp_path, future, "future.py"))])

    async def go():
        async with s:
            await s.connect(timeout=10)

    with pytest.raises(McpError, match="only speaks MCP 2027-03-30"):
        run(go())


def test_silent_legacy_server_falls_back_after_the_probe_times_out(tmp_path, monkeypatch):
    monkeypatch.setattr(mcp, "DISCOVER_TIMEOUT", 0.5)
    s = StdioSession(sys.executable, ["-I", str(_script(tmp_path, SILENT_LEGACY, "old.py"))])

    async def go():
        async with s:
            info = await s.connect(timeout=10)
            return info, s.modern, await s.list_tools()

    info, modern, tools = run(go())
    assert info["serverInfo"]["name"] == "old" and modern is False and tools == [{"name": "ping"}]


class ModernHttp:
    """A 2026-07-28 Streamable HTTP server that checks the routing headers on every POST."""

    def __init__(self):
        self.seen: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        body = json.loads(request.content)
        method, p = body["method"], body.get("params") or {}
        h = request.headers
        problem = None
        if h.get("mcp-protocol-version") != "2026-07-28" or h.get("mcp-method") != method:
            problem = "routing headers missing"
        elif p.get("_meta", {}).get("io.modelcontextprotocol/protocolVersion") != h.get("mcp-protocol-version"):
            problem = "header and _meta disagree"
        elif "mcp-session-id" in h:
            problem = "sessions are gone in 2026-07-28"
        if problem:
            return httpx.Response(400, json={"jsonrpc": "2.0", "id": body.get("id"),
                                             "error": {"code": -32600, "message": problem}})
        if method == "server/discover":
            result = {"supportedVersions": ["2026-07-28"], "capabilities": {"tools": {}}}
        elif method == "tools/list":
            result = {"tools": [{"name": "weather", "inputSchema": {"type": "object", "properties": {
                "region": {"type": "string", "x-mcp-header": "Region"}, "city": {"type": "string"}}}}]}
        elif method == "tools/call":
            if h.get("mcp-name") != p["name"] or h.get("mcp-param-region") != p["arguments"].get("region"):
                return httpx.Response(400, json={"jsonrpc": "2.0", "id": body["id"],
                                                 "error": {"code": -32600, "message": "Mcp-Name/Mcp-Param missing"}})
            result = {"content": [{"type": "text", "text": f"sunny in {p['arguments']['city']}"}]}
        else:
            return httpx.Response(400, json={"jsonrpc": "2.0", "id": body["id"], "error": {"code": -32601, "message": "nope"}})
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})


def test_modern_http_server_gets_the_routing_headers():
    fake = ModernHttp()

    async def go():
        client = httpx.AsyncClient(transport=httpx.MockTransport(fake))
        async with HttpSession("http://127.0.0.1:3000/mcp", client=client) as s:
            info = await s.connect()
            res = await s.call_tool("weather", {"region": "eu-west", "city": "Paris"})
        await client.aclose()
        return info, res

    info, res = run(go())
    assert info["protocolVersion"] == "2026-07-28"
    assert mcp.tool_result_text(res) == ("sunny in Paris", False)
    assert [json.loads(r.content)["method"] for r in fake.seen] == ["server/discover", "tools/list", "tools/call"]
    assert fake.seen[-1].headers["mcp-name"] == "weather"


def test_legacy_http_server_falls_back_to_initialize():
    from test_mcp import FakeHttpServer

    fake = FakeHttpServer()

    async def go():
        client = httpx.AsyncClient(transport=httpx.MockTransport(fake))
        async with HttpSession("http://127.0.0.1:3000/mcp", client=client) as s:
            info = await s.connect()
            tools = await s.list_tools()
        await client.aclose()
        return info, tools, s.modern

    info, tools, modern = run(go())
    assert info["protocolVersion"] == "2025-03-26" and modern is False and tools == [{"name": "search"}]
    assert [json.loads(r.content).get("method") for r in fake.seen if r.method == "POST"][:2] == ["server/discover", "initialize"]


def test_header_values_and_param_maps():
    assert header_value("weather") == "weather"
    assert header_value("café").startswith("=?base64?") and header_value(" x").startswith("=?base64?")
    schema = {"properties": {"a": {"x-mcp-header": "A"}, "n": {"type": "object", "properties": {"b": {"x-mcp-header": "B"}}},
                             "bad": {"x-mcp-header": "no spaces allowed"}}}
    assert param_header_map(schema) == {("a",): "A", ("n", "b"): "B"}


def test_tool_asking_for_more_input_is_reported():
    text, err = mcp.tool_result_text({"resultType": "input_required", "content": []})
    assert err and "more input" in text
