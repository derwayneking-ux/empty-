"""The Unreal bridges, against simulated plugins: a fake UnrealMCP TCP plugin and a fake EngineWire MCP endpoint.
(Neither replaces a check against a real Unreal Editor, which these tests cannot run.)"""

import asyncio
import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from atlas_core.gamedev import unreal
from atlas_core.gamedev.unreal import (COMMANDS, DEFAULT_MCP_URL, UnrealError, UnrealTcp, build_unreal_tools,
                                       enginewire_call, enginewire_risk, enginewire_target, probe, project_root,
                                       read_endpoint)
from atlas_core.security import Risk
from atlas_core.tools import ToolError


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]  # closed again, so nothing listens there


# --------------------------------------------------------------------------- a fake UnrealMCP plugin


class FakePlugin:
    """Answers like the UnrealMCP editor plugin: one JSON command per connection, reply in one or more chunks."""

    def __init__(self, reply=None, chunks=1, hang=False):
        self.reply = reply if reply is not None else {"status": "success", "result": {"message": "pong"}}
        self.chunks, self.hang, self.received = chunks, hang, []

    async def handle(self, reader, writer):
        data = await reader.read(8192)
        self.received.append(data)
        if self.hang:  # never answer; stop once the client gives up and closes
            await reader.read()
            writer.close()
            return
        raw = self.reply if isinstance(self.reply, bytes) else json.dumps(self.reply).encode()
        step = max(1, len(raw) // self.chunks)
        for i in range(0, len(raw), step):
            writer.write(raw[i:i + step])
            await writer.drain()
            await asyncio.sleep(0.02)
        writer.close()


async def serve(plugin):
    server = await asyncio.start_server(plugin.handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


def with_plugin(plugin, body):
    async def go():
        server, port = await serve(plugin)
        async with server:
            return await body(port)
    return asyncio.run(go())


def test_tcp_round_trip():
    plugin = FakePlugin({"status": "success", "result": {"actors": [{"name": "Floor"}] * 300}}, chunks=5)
    res = with_plugin(plugin, lambda port: UnrealTcp(port=port).send("get_actors_in_level"))
    assert len(res["actors"]) == 300  # read until the JSON is complete
    sent = plugin.received[0]
    assert json.loads(sent) == {"type": "get_actors_in_level", "params": {}} and not sent.endswith(b"\n")


@pytest.mark.parametrize("reply,expect", [
    ({"status": "error", "error": "Actor not found: Lamp"}, "Actor not found: Lamp"),
    ({"status": "success", "result": {"success": False, "message": "no"}}, None),
    ({"success": False, "message": "Blueprint is not compiled"}, "Blueprint is not compiled"),
    ([1, 2], "not a JSON object"),
    (b"", "without answering"),
    (b'{"status": "succ', "without a complete answer"),
])
def test_tcp_errors(reply, expect):
    plugin = FakePlugin(reply)
    if expect is None:  # a nested success:false inside the result is the caller's to read
        assert with_plugin(plugin, lambda port: UnrealTcp(port=port).send("x")) == {"success": False, "message": "no"}
        return
    with pytest.raises(UnrealError, match=expect):
        with_plugin(plugin, lambda port: UnrealTcp(port=port).send("x"))


def test_tcp_non_dict_result_and_timeout():
    assert with_plugin(FakePlugin({"status": "success", "result": [1]}),
                       lambda port: UnrealTcp(port=port).send("x")) == {"result": [1]}
    with pytest.raises(UnrealError, match="did not finish answering"):
        with_plugin(FakePlugin(hang=True), lambda port: UnrealTcp(port=port, timeout=0.3).send("x"))


def test_tcp_limits():
    with pytest.raises(UnrealError, match="reads at most 8000 bytes"):
        asyncio.run(UnrealTcp(port=free_port()).send("create_blueprint", {"name": "x" * 9000}))
    with pytest.raises(UnrealError, match="nothing answers on 127.0.0.1"):
        asyncio.run(UnrealTcp(port=free_port(), connect_timeout=1).send("ping"))


# --------------------------------------------------------------------------- EngineWire discovery


def make_project(tmp_path, token="tok-123", endpoint=None):
    root = tmp_path / "MyGame"
    mcp = root / "Saved" / "MCP"
    mcp.mkdir(parents=True)
    (root / "MyGame.uproject").write_text("{}")
    if token is not None:
        (mcp / "capability-token").write_text(token + "\n")
    if endpoint is not None:
        (mcp / "endpoint.json").write_text(json.dumps(endpoint))
    return root


def test_project_root(tmp_path):
    root = make_project(tmp_path)
    assert project_root(str(root / "MyGame.uproject")) == root
    assert project_root(f'"{root}"') == root
    assert project_root("  ") is None


def test_read_endpoint(tmp_path):
    good = {"pid": 42, "port": 3001, "state": "listening", "pluginVersion": "0.6.1"}
    assert read_endpoint(make_project(tmp_path / "a", endpoint=good)) == good
    for bad in [{"pid": 0, "port": 3001, "state": "listening"}, {"pid": 42, "port": 70000, "state": "listening"},
                {"pid": 42, "port": 3001, "state": "starting"}, {"pid": "42", "port": 3001, "state": "listening"}, [1]]:
        root = make_project(tmp_path / str(abs(hash(json.dumps(bad)))), endpoint=bad)
        assert read_endpoint(root) is None, bad
    assert read_endpoint(tmp_path / "nowhere") is None


def test_enginewire_target(tmp_path, monkeypatch):
    t = enginewire_target("")
    assert t.url == DEFAULT_MCP_URL and t.token == "" and "no Unreal project folder" in t.note

    live = {"pid": os.getpid(), "port": 3007, "state": "listening"}
    root = make_project(tmp_path / "live", endpoint=live)
    t = enginewire_target(str(root / "MyGame.uproject"))
    assert (t.url, t.token, t.note) == ("http://127.0.0.1:3007/mcp", "tok-123", "")

    # the editor that wrote endpoint.json is gone: do not connect at all
    monkeypatch.setattr(unreal, "_pid_alive", lambda pid: False)
    t = enginewire_target(str(root))
    assert t.url == "" and t.token == "" and "no longer running" in t.note
    monkeypatch.undo()
    closed = make_project(tmp_path / "closed", endpoint={"pid": os.getpid(), "port": 3007, "state": "closed_cleanly"})
    assert "editor closed" in enginewire_target(str(closed)).note

    # an address set by hand turns discovery off (as in EngineWire's own proxy)
    t = enginewire_target(str(root), "http://127.0.0.1:3999/mcp")
    assert t.url == "http://127.0.0.1:3999/mcp" and t.token == "tok-123"

    # the token never leaves this computer
    t = enginewire_target(str(root), "http://192.168.1.50:3000/mcp")
    assert t.url == "http://192.168.1.50:3000/mcp" and t.token == "" and "SSH tunnel" in t.note

    no_token = make_project(tmp_path / "fresh", token=None)
    t = enginewire_target(str(no_token))
    assert t.url == DEFAULT_MCP_URL and t.token == "" and "no capability token" in t.note
    assert unreal._pid_alive(os.getpid())


def test_enginewire_risk():
    assert enginewire_risk("actors", "list_actors", None) == Risk.READ
    assert enginewire_risk("assets", "get", None) == Risk.READ
    assert enginewire_risk("actors", "spawn", None) == Risk.CONTROL
    assert enginewire_risk("materials", "set_parameter", None) == Risk.CONTROL
    assert enginewire_risk("actors", "delete", None) == Risk.DESTRUCTIVE
    assert enginewire_risk("assets", "get_and_remove", None) == Risk.DESTRUCTIVE  # a destructive word anywhere wins
    assert enginewire_risk("editor", "quit", None) == Risk.DESTRUCTIVE
    assert enginewire_risk("actors", "list", {"grant": "abc"}) == Risk.DESTRUCTIVE  # consent: the plugin calls it destructive
    # running code in the editor can reach the whole PC: always asks, whatever the autonomy level (4 Dec review)
    for tool, action in [("python", "run"), ("editor", "execute_python"), ("editor", "console_command"),
                         ("system", "run_script"), ("project", "build"), ("editor", "get_console_output")]:
        assert enginewire_risk(tool, action, None) == Risk.EXECUTE, (tool, action)


# --------------------------------------------------------------------------- a fake EngineWire endpoint


class FakeEngineWire(ThreadingHTTPServer):
    def __init__(self, token="tok-123", tools=("unreal",)):
        super().__init__(("127.0.0.1", 0), _EngineWireHandler)
        self.token, self.tools, self.seen = token, list(tools), []
        self.thread = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}/mcp"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.shutdown()
        self.server_close()


class _EngineWireHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, obj=None, headers=None):
        raw = json.dumps(obj).encode() if obj is not None else b""
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_DELETE(self):
        self._send(200)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.headers.get("X-MCP-Capability-Token"), body))
        if self.headers.get("X-MCP-Capability-Token") != self.server.token:
            return self._send(403, {"error": "bad capability token"})
        if "id" not in body:
            return self._send(202)
        method, p = body["method"], body.get("params") or {}
        if method == "initialize":
            result = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "EngineWire", "version": "0.6.2"}, "capabilities": {}}
        elif method == "tools/list":
            result = {"tools": [{"name": n} for n in self.server.tools]}
        else:
            args = p["arguments"]
            if args["operation"] == "search":
                text = "actors.spawn - place an actor\nlights.create_point - add a point light"
            else:
                text = json.dumps({"echo": args})
            result = {"content": [{"type": "text", "text": text}], "isError": args.get("action") == "explode"}
        self._send(200, {"jsonrpc": "2.0", "id": body["id"], "result": result}, {"Mcp-Session-Id": "s-1"})


def live_project(tmp_path, ew):
    port = ew.server_address[1]
    return make_project(tmp_path, endpoint={"pid": os.getpid(), "port": port, "state": "listening"})


def test_enginewire_call(tmp_path):
    with FakeEngineWire() as ew:
        target = enginewire_target(str(live_project(tmp_path, ew)))
        assert target.url == ew.url
        text, err = asyncio.run(enginewire_call(target, {"operation": "execute", "tool": "actors", "action": "spawn"}))
        assert not err and json.loads(text)["echo"]["action"] == "spawn"
        assert {tok for tok, _ in ew.seen} == {"tok-123"}  # every request carried the token
        bad = unreal.Target(ew.url, "wrong", "check the token file")
        with pytest.raises(UnrealError, match="refused the request \\(HTTP 403\\).*check the token file"):
            asyncio.run(enginewire_call(bad, {"operation": "search", "query": "x"}))
    with pytest.raises(UnrealError, match="editor closed"):
        asyncio.run(enginewire_call(unreal.Target("", "", "Saved/MCP/endpoint.json says the editor closed"), {}))


# --------------------------------------------------------------------------- the tools and the status probe


def test_tools_with_both_bridges(settings, tmp_path):
    plugin = FakePlugin({"status": "success", "result": {"name": "Lamp", "class": "PointLight"}})

    async def go(port):
        settings.unreal_tcp_port = port
        with FakeEngineWire() as ew:
            settings.unreal_project = str(live_project(tmp_path, ew))
            tools = build_unreal_tools(settings)
            assert {t.category for t in tools.values()} == {"unreal"}

            # UnrealMCP plugin commands
            run_ = tools["unreal_run"]
            assert run_.risk({"command": "get_actors_in_level"}) == Risk.READ
            assert run_.risk({"command": "spawn_actor"}) == Risk.CONTROL
            assert run_.risk({"command": "delete_actor"}) == Risk.DESTRUCTIVE
            assert run_.risk({"command": "some_new_command"}) == Risk.DESTRUCTIVE  # unknown: always ask
            res = await run_.run({"command": "spawn_actor", "params": {"name": "Lamp", "type": "PointLight", "location": [0, 0, 300]}})
            assert res.ok and '"class": "PointLight"' in res.output and "untrusted" in res.output.lower()
            assert json.loads(plugin.received[-1])["params"]["location"] == [0, 0, 300]
            with pytest.raises(ToolError, match="params must be an object"):
                await run_.run({"command": "spawn_actor", "params": "Lamp"})
            with pytest.raises(ToolError, match="Give command and params"):
                await run_.run({"tool": "actors"})

            # EngineWire capabilities
            assert run_.risk({"tool": "actors", "action": "spawn"}) == Risk.CONTROL
            assert run_.risk({"tool": "actors", "action": "list", "consent": '{"grant": "g"}'}) == Risk.DESTRUCTIVE
            res = await run_.run({"tool": "actors", "action": "spawn", "params": {"class": "PointLight"},
                                  "consent": '{"grant": "g-1"}'})
            sent = json.loads(res.output[res.output.index("{"):res.output.rindex("}") + 1])["echo"]
            assert res.ok and sent == {"operation": "execute", "tool": "actors", "action": "spawn",
                                       "params": {"class": "PointLight"}, "consent": {"grant": "g-1"}}
            failed = await run_.run({"tool": "actors", "action": "explode"})
            assert not failed.ok and failed.data["error"]

            found = await tools["unreal_find"].run({"query": "point light"})
            assert "lights.create_point" in found.output and "spawn_actor" in found.output and found.data["enginewire"]

            described = await tools["unreal_describe"].run({"command": "spawn_actor"})
            assert described.output.startswith("spawn_actor (control): Place an actor in the level.")
            with pytest.raises(ToolError, match="no command"):
                await tools["unreal_describe"].run({"command": "nope"})
            ew_desc = await tools["unreal_describe"].run({"tool": "actors", "action": "spawn"})
            assert json.loads(ew_desc.output[ew_desc.output.index("{"):ew_desc.output.rindex("}") + 1])["echo"]["operation"] == "describe"

            st = await probe(settings)
            assert st["connected"] and st["unrealmcp"]["ok"] and st["enginewire"]["ok"]
            assert st["enginewire"]["tools"] == ["unreal"] and "version 0.6.2" in st["enginewire"]["detail"]
            status = await tools["unreal_status"].run({})
            assert status.output.startswith("Connected.")

    with_plugin(plugin, go)


def test_status_when_nothing_runs(settings, tmp_path):
    settings.unreal_tcp_port = free_port()
    settings.unreal_mcp_url = f"http://127.0.0.1:{free_port()}/mcp"
    settings.unreal_project = ""
    st = asyncio.run(probe(settings))
    assert not st["connected"] and "nothing answers" in st["unrealmcp"]["detail"]
    assert "nothing is answering" in st["enginewire"]["detail"]
    out = asyncio.run(build_unreal_tools(settings)["unreal_status"].run({}))
    assert out.output.startswith("Not connected.") and "gamedev_learn('unreal')" in out.output
    found = asyncio.run(build_unreal_tools(settings)["unreal_find"].run({"query": "blueprint variable"}))
    assert "create_variable" in found.output and "enginewire_error" in found.data


def test_older_enginewire_is_named(settings, tmp_path):
    with FakeEngineWire(tools=("manage_asset", "control_actor")) as ew:
        settings.unreal_project = str(live_project(tmp_path, ew))
        settings.unreal_tcp_port = free_port()
        st = asyncio.run(probe(settings))
    assert st["enginewire"]["ok"] and "older 0.5 plugin" in st["enginewire"]["detail"]


def test_command_table_is_consistent():
    assert len(COMMANDS) == 34
    for name, (risk, what, params) in COMMANDS.items():
        assert risk in (Risk.READ, Risk.CONTROL, Risk.DESTRUCTIVE) and what.endswith(".") and params, name
        if name.startswith(("delete_",)):
            assert risk == Risk.DESTRUCTIVE
        if name.startswith(("get_", "find_", "read_", "analyze_")) or name == "ping":
            assert risk == Risk.READ
