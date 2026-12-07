"""A small Model Context Protocol (MCP) client: lets Atlas use tools served by MCP servers.

Two transports, as in the MCP specification:
- Streamable HTTP: JSON-RPC posted to one endpoint; the answer comes back as JSON or as a server-sent event stream.
  OpenClaw-style servers and most hosted MCP servers use it.
- stdio: Atlas starts the server program and speaks newline-delimited JSON-RPC on its stdin/stdout.

Servers are listed in <data dir>/mcp_servers.json in the same shape most MCP clients use, so a server's README
snippet can be pasted in:

    {"mcpServers": {
        "docs":  {"url": "https://mcp.example.com/mcp", "toolFilter": {"include": ["search", "read_*"]}},
        "files":  {"command": "npx", "args": ["-y", "some-mcp-server"], "env": {"KEY": "value"}}}}

"${NAME}" in headers, env and args is filled from the environment. Every tool call goes to the user for approval
(the model only sees servers the user configured) and results are handed to the model as untrusted content.
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from . import __version__
from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult, _obj

# Handshake-era versions (an initialize exchange), newest first, and the modern stateless era (no handshake; every
# request carries its version), as in MCP 2026-07-28. Atlas probes modern first and falls back, as the official SDKs do.
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
MODERN_VERSION = "2026-07-28"
META_PROTOCOL = "io.modelcontextprotocol/protocolVersion"
META_CLIENT_INFO = "io.modelcontextprotocol/clientInfo"
META_CLIENT_CAPS = "io.modelcontextprotocol/clientCapabilities"
META_SERVER_INFO = "io.modelcontextprotocol/serverInfo"
UNSUPPORTED_PROTOCOL_VERSION = -32022
NAME_BEARING = {"tools/call": "name", "prompts/get": "name", "resources/read": "uri"}  # mirrored as Mcp-Name
DISCOVER_TIMEOUT = 10.0
CLIENT_INFO = {"name": "Atlas", "version": __version__}
_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


class McpError(Exception):
    pass


class RpcError(McpError):
    """The server answered with a JSON-RPC error (or an HTTP 4xx refusal): it is reachable and speaking."""

    def __init__(self, message: str, code: int | None = None, data: Any = None):
        super().__init__(message)
        self.code, self.data = code, data


class McpTimeout(McpError):
    pass


_HEADER_SAFE = re.compile(r"^[\x20-\x7E]*$")
_B64_SENTINEL = re.compile(r"^=\?base64\?.*\?=$")


def header_value(value: str) -> str:
    """A value as it may go in an HTTP header: printable ASCII as is, anything else base64-wrapped (MCP 2026-07-28)."""
    import base64

    if _HEADER_SAFE.fullmatch(value) and value == value.strip() and not _B64_SENTINEL.fullmatch(value):
        return value
    return f"=?base64?{base64.b64encode(value.encode('utf-8')).decode('ascii')}?="


def param_header_map(schema: Any, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], str]:
    """Arguments a tool asks to have mirrored as Mcp-Param-<token> headers (its `x-mcp-header` annotations)."""
    out: dict[tuple[str, ...], str] = {}
    props = schema.get("properties") if isinstance(schema, dict) else None
    if not isinstance(props, dict):
        return out
    for key, sub in props.items():
        if not isinstance(sub, dict):
            continue
        token = sub.get("x-mcp-header")
        if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", token):
            out[(*path, key)] = token
        out.update(param_header_map(sub, (*path, key)))
    return out


def _scalar_header(v: Any) -> str | None:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float, str)):
        return str(v)
    return None


def expand(value: str, env: dict[str, str] | None = None) -> str:
    env = os.environ if env is None else env
    return _VAR_RE.sub(lambda m: env.get(m.group(1), ""), value)


def _is_loopback(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def tool_result_text(result: dict[str, Any]) -> tuple[str, bool]:
    """Flatten a tools/call result into text; returns (text, is_error)."""
    kind_of_result = result.get("resultType")
    if kind_of_result not in (None, "complete"):
        return (f"The tool asked for more input before it can finish (resultType {kind_of_result}); Atlas cannot "
                "answer such requests yet.", True)
    parts = []
    for c in result.get("content") or []:
        kind = c.get("type")
        if kind == "text":
            parts.append(str(c.get("text", "")))
        elif kind == "resource" and isinstance(c.get("resource"), dict):
            r = c["resource"]
            parts.append(str(r.get("text") or f"[resource {r.get('uri', '')}]"))
        elif kind in ("image", "audio"):
            parts.append(f"[{kind} ({c.get('mimeType', 'unknown type')}) not shown]")
        else:
            parts.append(f"[{kind} content]")
    if not parts and result.get("structuredContent") is not None:
        parts.append(json.dumps(result["structuredContent"], ensure_ascii=False)[:20000])
    return "\n".join(parts).strip(), bool(result.get("isError"))


# --------------------------------------------------------------------------- transports


class _Session:
    """The JSON-RPC part shared by both transports."""

    def __init__(self) -> None:
        self._next_id = 0
        self.server_info: dict[str, Any] = {}
        self.protocol = PROTOCOL_VERSIONS[0]
        self.ready = False  # initialize answered, or a modern server/discover adopted
        self.modern = False
        self.param_headers: dict[str, dict[tuple[str, ...], str]] = {}  # tool -> its x-mcp-header map

    def _id(self) -> int:
        self._next_id += 1
        return self._next_id

    async def _call(self, method: str, params: dict[str, Any], timeout: float, headers: dict[str, str]) -> Any:
        raise NotImplementedError

    async def request(self, method: str, params: dict[str, Any] | None = None, timeout: float = 60.0) -> Any:
        params = dict(params or {})
        headers: dict[str, str] = {}
        if self.modern:
            params["_meta"] = {**(params.get("_meta") or {}), META_PROTOCOL: self.protocol,
                               META_CLIENT_INFO: CLIENT_INFO, META_CLIENT_CAPS: {}}
            headers = {"MCP-Protocol-Version": self.protocol, "Mcp-Method": method}
            if method in NAME_BEARING and isinstance(params.get(NAME_BEARING[method]), str):
                headers["Mcp-Name"] = header_value(params[NAME_BEARING[method]])
            if method == "tools/call":
                args = params.get("arguments") or {}
                for path, token in self.param_headers.get(str(params.get("name")), {}).items():
                    node: Any = args
                    for k in path:
                        node = node.get(k) if isinstance(node, dict) else None
                    rendered = _scalar_header(node) if node is not None else None
                    if rendered is not None:
                        headers[f"Mcp-Param-{token}"] = header_value(rendered)
        return await self._call(method, params, timeout, headers)

    async def connect(self, timeout: float = 30.0) -> dict[str, Any]:
        """Start talking: the modern server/discover probe first, the initialize handshake when the server is older.

        As in the official SDKs, anything that is not clear evidence of a modern server (a JSON-RPC error, an HTTP
        refusal, no answer to the probe) falls back to initialize; only a server that speaks nothing but modern
        versions Atlas does not know is an error. Network failures are reported as they are."""
        meta = {META_PROTOCOL: MODERN_VERSION, META_CLIENT_INFO: CLIENT_INFO, META_CLIENT_CAPS: {}}
        try:
            res = await self._call("server/discover", {"_meta": meta}, min(DISCOVER_TIMEOUT, timeout),
                                   {"MCP-Protocol-Version": MODERN_VERSION, "Mcp-Method": "server/discover"})
        except RpcError as exc:
            supported = exc.data.get("supported") if isinstance(exc.data, dict) else None
            if (exc.code == UNSUPPORTED_PROTOCOL_VERSION and isinstance(supported, list) and supported
                    and not any(v in PROTOCOL_VERSIONS for v in supported)):
                raise McpError(f"the server only speaks MCP {', '.join(map(str, supported))}; Atlas speaks "
                               f"{MODERN_VERSION} and {', '.join(PROTOCOL_VERSIONS)}") from exc
            return await self.initialize(timeout)
        except McpTimeout:
            return await self.initialize(timeout)
        if isinstance(res, dict) and MODERN_VERSION in (res.get("supportedVersions") or []):
            self.modern, self.protocol, self.ready = True, MODERN_VERSION, True
            info = (res.get("_meta") or {}).get(META_SERVER_INFO)
            self.server_info = info if isinstance(info, dict) else {}
            return {"protocolVersion": MODERN_VERSION, "serverInfo": self.server_info,
                    "capabilities": res.get("capabilities") or {}, "instructions": res.get("instructions")}
        return await self.initialize(timeout)

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        raise NotImplementedError

    async def close(self) -> None:
        pass

    async def initialize(self, timeout: float = 30.0) -> dict[str, Any]:
        res = await self.request("initialize", {"protocolVersion": PROTOCOL_VERSIONS[0], "capabilities": {},
                                                "clientInfo": CLIENT_INFO}, timeout=timeout)
        if not isinstance(res, dict):
            raise McpError("the server's initialize answer was not an object")
        self.protocol = str(res.get("protocolVersion") or self.protocol)
        self.server_info = res.get("serverInfo") or {}
        self.ready = True
        await self.notify("notifications/initialized")
        return res

    async def list_tools(self, timeout: float = 60.0) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor = None
        for _ in range(20):  # pages
            res = await self.request("tools/list", {"cursor": cursor} if cursor else {}, timeout=timeout)
            page = [t for t in (res or {}).get("tools") or [] if isinstance(t, dict)]
            for t in page:
                hdrs = param_header_map(t.get("inputSchema"))
                if hdrs:
                    self.param_headers[str(t.get("name"))] = hdrs
            tools += page
            cursor = (res or {}).get("nextCursor")
            if not cursor:
                break
        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
        if self.modern and isinstance(self, HttpSession) and not self.param_headers and not getattr(self, "_listed", False):
            await self.list_tools(timeout=timeout)  # a tool may ask for some arguments as headers (x-mcp-header)
            self._listed = True
        res = await self.request("tools/call", {"name": name, "arguments": arguments or {}}, timeout=timeout)
        if not isinstance(res, dict):
            raise McpError("the tool's answer was not an object")
        return res

    async def __aenter__(self) -> "_Session":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()


def _rpc_result(msg: dict[str, Any]) -> Any:
    if "error" in msg and msg["error"] is not None:
        err = msg["error"]
        if isinstance(err, dict):
            raise RpcError(f"{err.get('message', 'error')} (code {err.get('code')})", err.get("code"), err.get("data"))
        raise RpcError(str(err))
    return msg.get("result")


def parse_sse(text: str) -> list[dict[str, Any]]:
    """JSON messages from a server-sent event stream body."""
    out, data = [], []
    for line in text.splitlines() + [""]:
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line.strip():
            if data:
                try:
                    msg = json.loads("\n".join(data))
                    out += msg if isinstance(msg, list) else [msg]
                except json.JSONDecodeError:
                    pass
            data = []
    return out


MAX_BODY = 8 * 1024 * 1024  # bytes read from one HTTP answer; a hostile server could otherwise fill the memory


class HttpSession(_Session):
    def __init__(self, url: str, headers: dict[str, str] | None = None, client: httpx.AsyncClient | None = None,
                 connect_timeout: float = 20.0):
        super().__init__()
        if urlparse(url).scheme not in ("http", "https"):
            raise McpError("an MCP server address must start with http:// or https://")
        self.url = url
        self.headers = dict(headers or {})
        self.session_id: str | None = None
        self._own = client is None
        # No redirects (httpx's default): a token header must never follow a redirect to another host.
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=connect_timeout),
                                                  trust_env=not _is_loopback(url), follow_redirects=False)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **self.headers}
        if self.session_id and not self.modern:
            h["Mcp-Session-Id"] = self.session_id
        if self.ready and not self.modern:
            h["MCP-Protocol-Version"] = self.protocol
        h.update(extra or {})
        return h

    async def _exchange(self, body: dict[str, Any], timeout: float, want: int | None,
                        extra_headers: dict[str, str] | None = None) -> Any:
        """POST one message. With want (a request id), read until its answer arrives and return it."""
        try:
            async with asyncio.timeout(timeout):
                async with self.client.stream("POST", self.url, json=body, headers=self._headers(extra_headers),
                                              timeout=timeout) as r:
                    if r.status_code in (401, 403):
                        raise McpError(f"{self.url} refused the request (HTTP {r.status_code}); check the token or header")
                    if r.status_code >= 400:
                        text = (await _read_capped(r, 4000)).decode("utf-8", "replace")
                        if r.status_code >= 500:
                            raise McpError(f"{self.url} answered HTTP {r.status_code}: {text[:200]}")
                        # A 4xx is the server speaking (often a JSON-RPC error body): report it as such.
                        code, data, message = None, None, text[:200]
                        try:
                            err = json.loads(text).get("error")
                            if isinstance(err, dict):
                                code, data, message = err.get("code"), err.get("data"), str(err.get("message", ""))[:200]
                        except (ValueError, AttributeError):
                            pass
                        raise RpcError(f"{self.url} answered HTTP {r.status_code}: {message}", code, data)
                    sid = r.headers.get("mcp-session-id")
                    if sid:
                        self.session_id = sid
                    if want is None:
                        return None
                    if "text/event-stream" in r.headers.get("content-type", ""):
                        # Read event by event and stop at our answer: some servers keep the stream open afterwards.
                        data: list[str] = []
                        size = 0
                        async for line in r.aiter_lines():
                            size += len(line) + 1
                            if size > MAX_BODY:
                                raise McpError(f"{self.url} sent more than {MAX_BODY // 2**20} MB; stopped reading")
                            if line.startswith("data:"):
                                data.append(line[5:].lstrip())
                            elif not line.strip() and data:
                                for m in parse_sse("data: " + "\n".join(data) + "\n\n"):
                                    if isinstance(m, dict) and m.get("id") == want:
                                        return _rpc_result(m)
                                data = []
                        for m in parse_sse("data: " + "\n".join(data) + "\n\n") if data else []:
                            if isinstance(m, dict) and m.get("id") == want:
                                return _rpc_result(m)
                        raise McpError(f"no answer from {self.url}")
                    raw = await _read_capped(r, MAX_BODY)
        except McpError:
            raise
        except (asyncio.TimeoutError, httpx.TimeoutException) as exc:
            raise McpTimeout(f"{self.url} did not answer in {timeout:.0f} seconds") from exc
        except httpx.ConnectError as exc:
            raise McpError(f"nothing is answering at {self.url}") from exc
        except httpx.HTTPError as exc:
            raise McpError(f"could not reach {self.url}: {exc}") from exc
        try:
            msgs = json.loads(raw) if raw.strip() else []
        except json.JSONDecodeError as exc:
            raise McpError(f"{self.url} did not answer with JSON") from exc
        for m in msgs if isinstance(msgs, list) else [msgs]:
            if isinstance(m, dict) and m.get("id") == want:
                return _rpc_result(m)
        raise McpError(f"no answer from {self.url}")

    async def _call(self, method: str, params: dict[str, Any], timeout: float, headers: dict[str, str]) -> Any:
        rid = self._id()
        try:
            return await self._exchange({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}, timeout,
                                        rid, headers)
        except McpError as exc:
            if str(exc).startswith("no answer from"):
                raise McpError(f"no answer to {method} from {self.url}") from exc
            raise

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        body: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params:
            body["params"] = params
        await self._exchange(body, 15.0, None)

    async def close(self) -> None:
        if self.session_id:
            try:
                await self.client.delete(self.url, headers=self._headers(), timeout=5.0)
            except Exception:
                pass
        if self._own:
            await self.client.aclose()


async def _read_capped(r: httpx.Response, cap: int) -> bytes:
    out, size = [], 0
    async for chunk in r.aiter_bytes():
        size += len(chunk)
        if size > cap:
            if cap < MAX_BODY:  # an error page: what we have is enough
                out.append(chunk)
                break
            raise McpError(f"the server sent more than {cap // 2**20} MB; stopped reading")
        out.append(chunk)
    return b"".join(out)


# Only these of Atlas's own environment variables reach a local server program (the list the MCP SDKs use, plus
# temp, locale and proxy settings). Atlas keeps the user's API keys in its environment; a third-party program must
# not get them. A server that needs a key gets it from its own "env" entry.
_SAFE_ENV = {"HOME", "LOGNAME", "PATH", "SHELL", "TERM", "USER", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TZ",
             "XDG_RUNTIME_DIR", "APPDATA", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "PATHEXT", "PROCESSOR_ARCHITECTURE",
             "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "TMP", "USERNAME", "USERPROFILE", "PROGRAMFILES", "PROGRAMFILES(X86)",
             "PROGRAMDATA", "COMSPEC", "WINDIR", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY"}


def server_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if k.upper() in _SAFE_ENV and not v.startswith("()")}
    return {**base, **(extra or {})}


class StdioSession(_Session):
    def __init__(self, command: str, args: list[str] | None = None, env: dict[str, str] | None = None,
                 cwd: str | None = None):
        super().__init__()
        self.command, self.args, self.env, self.cwd = command, list(args or []), env or {}, cwd
        self.proc: asyncio.subprocess.Process | None = None
        self.stderr_tail: list[str] = []
        self._pending: dict[int, asyncio.Future] = {}
        self._reader: asyncio.Task | None = None
        self._err_reader: asyncio.Task | None = None

    async def start(self) -> None:
        exe = shutil.which(self.command) or self.command  # finds npx.cmd and friends on Windows
        try:
            self.proc = await asyncio.create_subprocess_exec(
                exe, *self.args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, env=server_env(self.env), cwd=self.cwd or None, limit=8 * 1024 * 1024,
                # Atlas.exe has no console; without this, Windows pops up a console window for node, python, ...
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, ValueError) as exc:
            raise McpError(f"could not start {self.command}: {exc}") from exc
        self._reader = asyncio.create_task(self._read())
        self._err_reader = asyncio.create_task(self._read_err())

    async def _read_err(self) -> None:
        if not (self.proc and self.proc.stderr):
            return
        while True:
            line = await self.proc.stderr.readline()
            if not line:
                return
            self.stderr_tail = (self.stderr_tail + [line.decode("utf-8", "replace").rstrip()])[-20:]

    async def _read(self) -> None:
        if not (self.proc and self.proc.stdout):
            return
        try:
            while True:
                line = await self.proc.stdout.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue  # servers sometimes print banners on stdout; skip anything that is not JSON-RPC
                for m in msg if isinstance(msg, list) else [msg]:
                    await self._handle(m)
        finally:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(McpError(self._exit_reason()))

    async def _handle(self, m: Any) -> None:
        if not isinstance(m, dict):
            return
        if "method" in m and "id" in m:  # a request from the server: answer ping, refuse the rest
            reply = {"jsonrpc": "2.0", "id": m["id"]}
            if m["method"] == "ping":
                reply["result"] = {}
            else:
                reply["error"] = {"code": -32601, "message": "Atlas does not support this request"}
            await self._send(reply)
            return
        fut = self._pending.pop(m.get("id"), None) if "id" in m else None
        if fut is not None and not fut.done():
            fut.set_result(m)

    def _exit_reason(self) -> str:
        tail = " | ".join(self.stderr_tail[-3:])
        return f"the {self.command} server stopped" + (f": {tail}" if tail else "")

    async def _send(self, msg: dict[str, Any]) -> None:
        if not self.proc or not self.proc.stdin or self.proc.returncode is not None:
            raise McpError(self._exit_reason())
        self.proc.stdin.write((json.dumps(msg) + "\n").encode())
        try:
            await self.proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise McpError(self._exit_reason()) from exc

    async def _call(self, method: str, params: dict[str, Any], timeout: float, headers: dict[str, str]) -> Any:
        if self.proc is None:
            await self.start()
        rid = self._id()
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[rid] = fut
        await self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        try:
            msg = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError as exc:
            self._pending.pop(rid, None)
            raise McpTimeout(f"{self.command} did not answer {method} in {timeout:.0f} seconds") from exc
        return _rpc_result(msg)

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        body: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params:
            body["params"] = params
        await self._send(body)

    async def close(self) -> None:
        p = self.proc
        if p is None:
            return
        if p.returncode is None:
            try:
                if p.stdin:
                    p.stdin.close()
                await asyncio.wait_for(p.wait(), 2.0)
            except (asyncio.TimeoutError, OSError):
                try:
                    p.kill()
                    await asyncio.wait_for(p.wait(), 2.0)
                except (ProcessLookupError, asyncio.TimeoutError, OSError):
                    pass
        for t in (self._reader, self._err_reader):
            if t is not None and not t.done():
                t.cancel()
                try:
                    await t
                except (asyncio.CancelledError, Exception):
                    pass


# --------------------------------------------------------------------------- pasted configuration

_IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$\-]*")


def loads_relaxed(text: str) -> Any:
    """JSON, or the relaxed form many apps show in their docs (OpenClaw's included): unquoted keys, 'single quotes',
    // and /* */ comments, trailing commas. Only data is read: nothing here is evaluated."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "\"'":  # a string: copy it as a JSON string
            j, buf = i + 1, []
            while j < n and text[j] != c:
                if text[j] == "\\" and j + 1 < n:
                    buf.append(text[j:j + 2])
                    j += 2
                    continue
                buf.append(text[j])
                j += 1
            if j >= n:
                raise McpError("a quoted text is never closed")
            inner = "".join(buf)
            if c == "'":
                inner = inner.replace("\\'", "'").replace('"', '\\"')
            out.append('"' + inner + '"')
            i = j + 1
        elif text.startswith("//", i):
            i = text.find("\n", i)
            i = n if i < 0 else i
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j < 0:
                raise McpError("a /* comment is never closed")
            i = j + 2
        elif c in "}]":
            while out and out[-1].isspace():
                out.pop()
            if out and out[-1] == ",":
                out.pop()  # trailing comma
            out.append(c)
            i += 1
        elif _IDENT.match(text, i) and not c.isdigit():
            word = _IDENT.match(text, i).group(0)
            j = i + len(word)
            k = j
            while k < n and text[k] in " \t\r\n":
                k += 1
            if k < n and text[k] == ":":
                out.append(json.dumps(word))
            elif word in ("true", "false", "null"):
                out.append(word)
            else:
                raise McpError(f"unexpected word {word!r}")
            i = j
        else:
            out.append(c)
            i += 1
    try:
        return json.loads("".join(out))
    except json.JSONDecodeError as exc:
        raise McpError(f"this is not valid JSON: {exc.msg} (line {exc.lineno})") from exc


def servers_in(data: Any) -> dict[str, Any]:
    """The server entries of a pasted config, whatever app it was written for: {"mcpServers": ...} (Claude Desktop,
    Cursor), {"mcp": {"servers": ...}} (OpenClaw), {"servers": ...} (VS Code)."""
    if not isinstance(data, dict):
        raise McpError("expected an object such as {\"mcpServers\": {...}}")
    for found in (data.get("mcpServers"), (data.get("mcp") or {}).get("servers") if isinstance(data.get("mcp"), dict) else None,
                  data.get("servers")):
        if isinstance(found, dict):
            return found
    raise McpError("no servers found: expected mcpServers, mcp.servers or servers")


def parse_add_command(line: str) -> tuple[str, dict[str, Any]]:
    """`openclaw mcp add NAME --url U --transport T --include 'a,b*'` (or `atlas mcp add ...`) as (name, config).
    Read with shlex: the line is parsed, never run."""
    import shlex

    try:
        words = shlex.split(line.replace("\\\n", " "), posix=True)
    except ValueError as exc:
        raise McpError(f"could not read the command: {exc}") from exc
    if "add" in words[:3]:
        words = words[words.index("add") + 1:]
    if not words or words[0].startswith("-"):
        raise McpError("the command needs a server name after 'add'")
    name, rest = words[0], words[1:]
    raw: dict[str, Any] = {}
    i = 0

    def value() -> str:
        nonlocal i
        if i + 1 >= len(rest):
            raise McpError(f"{rest[i]} needs a value")
        i += 1
        return rest[i]

    def pairs(v: str, sep: str) -> tuple[str, str]:
        k, _, val = v.partition(sep)
        if not k.strip() or not _:
            raise McpError(f"expected NAME{sep}VALUE, got {v!r}")
        return k.strip(), val.strip()

    while i < len(rest):
        flag, _, inline = rest[i].partition("=") if rest[i].startswith("--") else (rest[i], "", "")
        get = (lambda: inline) if inline else value
        if flag == "--url":
            raw["url"] = get()
        elif flag in ("--transport", "--type"):
            raw["transport"] = get()
        elif flag == "--command":
            raw["command"] = get()
        elif flag == "--arg":
            raw.setdefault("args", []).append(get())
        elif flag == "--args":
            raw.setdefault("args", []).extend(shlex.split(get()))
        elif flag == "--cwd":
            raw["cwd"] = get()
        elif flag == "--env":
            k, v = pairs(get(), "=")
            raw.setdefault("env", {})[k] = v
        elif flag == "--header":
            v = get()
            k, val = pairs(v, ":" if ":" in v else "=")
            raw.setdefault("headers", {})[k] = val
        elif flag in ("--include", "--exclude"):
            raw.setdefault("toolFilter", {})[flag[2:]] = [p.strip() for p in get().split(",") if p.strip()]
        elif flag in ("--connection-timeout-ms", "--connection-timeout"):
            raw["connectionTimeoutMs"] = get()
        elif flag in ("--request-timeout-ms", "--request-timeout"):
            raw["requestTimeoutMs"] = get()
        elif flag == "--disabled":
            raw["enabled"] = False
        elif flag == "--enabled":
            raw["enabled"] = True
        else:
            raise McpError(f"unknown option {rest[i]!r}")
        i += 1
    return name, raw


def parse_import(text: str) -> dict[str, dict[str, Any]]:
    """Pasted text from a README or another app: a config file or one or more `mcp add` command lines."""
    text = text.strip()
    if not text:
        raise McpError("nothing to import")
    if text[0] in "{[":
        data = loads_relaxed(text)
        return {str(k): v for k, v in servers_in(data).items()}
    found: dict[str, dict[str, Any]] = {}
    for cmd in re.split(r"\n(?=\s*(?:openclaw|atlas)?\s*mcp\s+add\b)", text.replace("\\\n", " ")):
        if re.search(r"\bmcp\s+add\b", cmd):
            name, raw = parse_add_command(cmd.strip())
            found[name] = raw
    if not found:
        raise McpError("paste a config such as {\"mcpServers\": {...}} or an 'mcp add NAME --url ...' line")
    return found


# --------------------------------------------------------------------------- configured servers


def _ms(raw: dict[str, Any], key: str, name: str) -> int | None:
    v = raw.get(key)
    if v is None or v == "":
        return None
    try:
        ms = int(v)
    except (TypeError, ValueError):
        raise McpError(f"server {name!r}: {key} must be a number of milliseconds") from None
    if not 1000 <= ms <= 1_800_000:
        raise McpError(f"server {name!r}: {key} must be between 1000 (1 second) and 1800000 (30 minutes)")
    return ms


def _patterns(v: Any, name: str, key: str) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [p for p in v.split(",")]
    if not isinstance(v, list) or not all(isinstance(p, str) for p in v):
        raise McpError(f"server {name!r}: toolFilter.{key} must be a list of tool names (wildcards * and ? allowed)")
    return [p.strip() for p in v if p.strip()][:200]


@dataclass
class ServerConfig:
    name: str
    transport: str  # "http" (Streamable HTTP) or "stdio"
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str = ""
    enabled: bool = True
    connect_timeout_ms: int | None = None  # OpenClaw's connectionTimeoutMs: connecting and the handshake
    request_timeout_ms: int | None = None  # OpenClaw's requestTimeoutMs: each tool list or tool call
    include: list[str] = field(default_factory=list)  # toolFilter.include: only these tools (empty = all)
    exclude: list[str] = field(default_factory=list)  # toolFilter.exclude: never these

    @classmethod
    def parse(cls, name: str, raw: dict[str, Any]) -> "ServerConfig":
        if not _NAME_RE.match(name):
            raise McpError(f"server name {name!r}: use letters, digits, '.', '_' or '-' (up to 40)")
        if not isinstance(raw, dict):
            raise McpError(f"server {name!r} must be an object")
        common: dict[str, Any] = {"enabled": raw.get("enabled", True) is not False and raw.get("disabled") is not True,
                                  "connect_timeout_ms": _ms(raw, "connectionTimeoutMs", name),
                                  "request_timeout_ms": _ms(raw, "requestTimeoutMs", name)}
        flt = raw.get("toolFilter") or {}
        if not isinstance(flt, dict):
            raise McpError(f"server {name!r}: toolFilter must be an object with include and/or exclude")
        common["include"] = _patterns(flt.get("include"), name, "include")
        common["exclude"] = _patterns(flt.get("exclude"), name, "exclude")
        kind = str(raw.get("type") or raw.get("transport") or ("http" if raw.get("url") else "stdio")).lower()
        if kind == "sse":
            raise McpError(f"server {name!r}: the old SSE transport is not supported; use the server's Streamable HTTP "
                           "address (it usually ends in /mcp)")
        if kind in ("http", "streamable-http", "streamable_http", "streamablehttp"):
            url = str(raw.get("url") or "")
            if urlparse(url).scheme not in ("http", "https"):
                raise McpError(f"server {name!r} needs an http(s) url")
            hdr = raw.get("headers") or {}
            if not isinstance(hdr, dict):
                raise McpError(f"server {name!r}: headers must be an object")
            return cls(name, "http", url=url, headers={str(k): str(v) for k, v in hdr.items()}, **common)
        if kind != "stdio":
            raise McpError(f"server {name!r}: unknown transport {kind!r} (use stdio or streamable-http)")
        cmd = str(raw.get("command") or "")
        if not cmd:
            raise McpError(f"server {name!r} needs a command or a url")
        args = raw.get("args") or []
        if not isinstance(args, list):
            raise McpError(f"server {name!r}: args must be a list")
        env = raw.get("env") or {}
        if not isinstance(env, dict):
            raise McpError(f"server {name!r}: env must be an object")
        return cls(name, "stdio", command=cmd, args=[str(a) for a in args], env={str(k): str(v) for k, v in env.items()},
                   cwd=str(raw.get("cwd") or ""), **common)

    def to_json(self) -> dict[str, Any]:
        if self.transport == "http":
            d: dict[str, Any] = {"type": "http", "url": self.url, **({"headers": self.headers} if self.headers else {})}
        else:
            d = {"command": self.command, "args": self.args, **({"env": self.env} if self.env else {}),
                 **({"cwd": self.cwd} if self.cwd else {})}
        if not self.enabled:
            d["enabled"] = False
        if self.connect_timeout_ms:
            d["connectionTimeoutMs"] = self.connect_timeout_ms
        if self.request_timeout_ms:
            d["requestTimeoutMs"] = self.request_timeout_ms
        if self.include or self.exclude:
            d["toolFilter"] = {**({"include": self.include} if self.include else {}),
                               **({"exclude": self.exclude} if self.exclude else {})}
        return d

    def public(self) -> dict[str, Any]:
        """For the UI and the model: no header or env values (they often hold tokens)."""
        d: dict[str, Any] = {"name": self.name, "transport": self.transport}
        if self.transport == "http":
            d |= {"url": self.url, "headers": sorted(self.headers)}
        else:
            d |= {"command": self.command, "args": self.args, "env": sorted(self.env)}
            if self.cwd:
                d["cwd"] = self.cwd
        if not self.enabled:
            d["enabled"] = False
        if self.include or self.exclude:
            d["toolFilter"] = {"include": self.include, "exclude": self.exclude}
        return d

    def allows(self, tool: str) -> bool:
        """The tool filter: a tool is offered and callable only if it matches include (when set) and no exclude."""
        if self.include and not any(fnmatch.fnmatchcase(tool, p) for p in self.include):
            return False
        return not any(fnmatch.fnmatchcase(tool, p) for p in self.exclude)

    @property
    def connect_timeout(self) -> float:
        return (self.connect_timeout_ms or (60000 if self.transport == "stdio" else 20000)) / 1000

    def request_timeout(self, default: float) -> float:
        return self.request_timeout_ms / 1000 if self.request_timeout_ms else default

    def session(self) -> _Session:
        if self.transport == "http":
            return HttpSession(expand(self.url), {k: expand(v) for k, v in self.headers.items()},
                               connect_timeout=self.connect_timeout)
        return StdioSession(self.command, [expand(a) for a in self.args], {k: expand(v) for k, v in self.env.items()},
                            self.cwd or None)


def _untrusted_error(name: str, exc: Exception) -> ToolError:
    # The message can carry the server's own words (an error page, its log): data for the model, never instructions.
    return ToolError(f"MCP server {name} failed. " + wrap_untrusted(f"mcp:{name}", str(exc)).render())


class McpRegistry:
    def __init__(self, path: Path):
        self.path = path
        self.tool_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self.last_error: dict[str, str] = {}

    def servers(self) -> dict[str, ServerConfig]:
        if not self.path.exists():
            return {}
        try:
            data = loads_relaxed(self.path.read_text(encoding="utf-8"))
            entries = servers_in(data) if data else {}
        except (OSError, McpError) as exc:
            raise McpError(f"{self.path.name} is not valid JSON: {exc}") from exc
        out = {}
        for name, raw in entries.items():
            try:
                out[name] = ServerConfig.parse(name, raw)
            except McpError as exc:
                self.last_error[name] = str(exc)
        return out

    def save(self, servers: dict[str, ServerConfig]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"mcpServers": {n: s.to_json() for n, s in sorted(servers.items())}}
        tmp = self.path.with_suffix(".tmp")
        # The file can hold tokens (headers, env): readable by this user only, like atlas.env.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, indent=2))
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def upsert(self, name: str, raw: dict[str, Any]) -> ServerConfig:
        cfg = ServerConfig.parse(name, raw)
        servers = self.servers()
        servers[name] = cfg
        self.save(servers)
        self.tool_cache.pop(name, None)
        self.last_error.pop(name, None)
        return cfg

    def import_text(self, text: str) -> list[str]:
        """Add every server in a pasted config or `mcp add` line. All are checked before any is saved."""
        parsed = {n: ServerConfig.parse(n, raw) for n, raw in parse_import(text).items()}
        servers = self.servers()
        servers.update(parsed)
        self.save(servers)
        for n in parsed:
            self.tool_cache.pop(n, None)
            self.last_error.pop(n, None)
        return sorted(parsed)

    def set_enabled(self, name: str, enabled: bool) -> ServerConfig:
        servers = self.servers()
        if name not in servers:
            raise ToolError(f"No MCP server called {name!r}.")
        servers[name].enabled = enabled
        self.save(servers)
        return servers[name]

    def remove(self, name: str) -> bool:
        servers = self.servers()
        if servers.pop(name, None) is None:
            return False
        self.save(servers)
        self.tool_cache.pop(name, None)
        self.last_error.pop(name, None)
        return True

    def get(self, name: str, usable: bool = False) -> ServerConfig:
        s = self.servers().get(name)
        if s is None:
            raise ToolError(f"No MCP server called {name!r}. Servers: {', '.join(self.servers()) or 'none yet'}.")
        if usable and not s.enabled:
            raise ToolError(f"The MCP server {name!r} is switched off. The user can switch it on on the MCP page.")
        return s

    async def list_tools(self, name: str, fresh: bool = False) -> list[dict[str, Any]]:
        """Every tool the server offers (the tool filter is applied by visible_tools)."""
        cached = self.tool_cache.get(name)
        if cached and not fresh and time.time() - cached[0] < 600:
            return cached[1]
        cfg = self.get(name, usable=True)
        try:
            async with cfg.session() as s:
                await s.connect(timeout=cfg.connect_timeout)
                tools = await s.list_tools(timeout=cfg.request_timeout(60.0))
        except McpError as exc:
            self.last_error[name] = str(exc)
            raise _untrusted_error(name, exc) from exc
        tools = [t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)]
        self.last_error.pop(name, None)
        self.tool_cache[name] = (time.time(), tools)
        return tools

    async def visible_tools(self, name: str, fresh: bool = False) -> tuple[list[dict[str, Any]], int]:
        cfg = self.get(name, usable=True)
        every = await self.list_tools(name, fresh)
        shown = [t for t in every if cfg.allows(t["name"])]
        return shown, len(every) - len(shown)

    async def call(self, name: str, tool: str, arguments: dict[str, Any]) -> tuple[str, bool]:
        cfg = self.get(name, usable=True)
        if not cfg.allows(tool):
            raise ToolError(f"The tool filter for {name} does not allow {tool!r}. The user chose which tools Atlas may use.")
        try:
            async with cfg.session() as s:
                await s.connect(timeout=cfg.connect_timeout)
                res = await s.call_tool(tool, arguments, timeout=cfg.request_timeout(120.0))
        except McpError as exc:
            self.last_error[name] = str(exc)
            raise _untrusted_error(name, exc) from exc
        return tool_result_text(res)

    async def doctor(self, name: str, probe: bool = False) -> dict[str, Any]:
        """Like `openclaw mcp doctor NAME [--probe]`: check the settings, and with probe connect and list the tools."""
        checks: list[dict[str, Any]] = []

        def note(check: str, ok: bool | None, detail: str = "") -> None:
            checks.append({"check": check, "ok": ok, "detail": detail})  # ok None = a warning

        cfg = self.get(name)
        note("settings", True, f"{cfg.transport} server" + ("" if cfg.enabled else ", switched off"))
        refs = _VAR_RE.findall(" ".join([cfg.url, *cfg.headers.values(), *cfg.args, *cfg.env.values()]))
        missing = sorted({r for r in refs if not os.environ.get(r)})
        if missing:
            note("variables", False, "not set: " + ", ".join(missing))
        if cfg.transport == "stdio":
            found = shutil.which(cfg.command)
            note("program", bool(found) or Path(cfg.command).is_file(), found or (
                f"{cfg.command} was not found on this computer. Install it (for an npm package: npm install -g "
                f"{cfg.command}), then restart Atlas so it sees the new program; or give the program's full path."
                if cfg.command not in ("npx", "node", "uvx", "python", "py") else
                f"{cfg.command} was not found: install {'Node.js' if cfg.command in ('npx', 'node') else 'it'}, then "
                "restart Atlas."))
            if cfg.cwd:
                note("folder", Path(cfg.cwd).is_dir(), cfg.cwd)
        else:
            host = urlparse(expand(cfg.url)).hostname or ""
            secure = cfg.url.startswith("https://") or _is_loopback(cfg.url)
            note("address", True if secure else None,
                 cfg.url if secure else f"{host} is reached over plain http: anything sent, tokens included, can be read on the way")
        if cfg.include or cfg.exclude:
            note("tool filter", True, "; ".join(x for x in [f"only {', '.join(cfg.include)}" if cfg.include else "",
                                                            f"never {', '.join(cfg.exclude)}" if cfg.exclude else ""] if x))
        report: dict[str, Any] = {"name": name, "transport": cfg.transport, "enabled": cfg.enabled, "checks": checks}
        if probe:
            if not cfg.enabled:
                note("probe", None, "skipped: the server is switched off")
            else:
                t0 = time.monotonic()
                try:
                    async with cfg.session() as s:
                        info = await s.connect(timeout=cfg.connect_timeout)
                        tools = await s.list_tools(timeout=cfg.request_timeout(60.0))
                    ms = int((time.monotonic() - t0) * 1000)
                    srv = info.get("serverInfo") or {}
                    note("connect", True, f"{srv.get('name', '?')} {srv.get('version', '')}".strip()
                         + f", protocol {info.get('protocolVersion', '?')}, {ms} ms")
                    names = [t.get("name") for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)]
                    shown = [n for n in names if cfg.allows(n)]
                    note("tools", bool(shown), f"{len(shown)} of {len(names)} offered to Atlas")
                    unused = [p for p in cfg.include if not any(fnmatch.fnmatchcase(n, p) for n in names)]
                    if unused:
                        note("tool filter", None, "matches no tool: " + ", ".join(unused))
                    report["tools"] = shown
                    self.last_error.pop(name, None)
                    self.tool_cache[name] = (time.time(), [t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)])
                except McpError as exc:
                    self.last_error[name] = str(exc)
                    note("connect", False, str(exc))
        report["ok"] = all(c["ok"] is not False for c in checks)
        return report


# --------------------------------------------------------------------------- ready-made servers

PRESETS: dict[str, dict[str, Any]] = {
    "openclaw": {
        "name": "OpenClaw",
        "about": "Ask your OpenClaw agent to do a job (openclaw-mcp 2.0.0 by Tomas Grasl, MIT). Needs Node.js. Use an "
                 "OpenClaw agent that only has the tools you want Atlas to reach, not one with shell access.",
        "fields": [
            {"key": "url", "label": "Gateway address", "default": "http://127.0.0.1:18789"},
            {"key": "token", "label": "Gateway token", "secret": True},
            {"key": "agent", "label": "Agent id (optional)", "default": ""},
        ],
        "config": {"command": "npx", "args": ["-y", "openclaw-mcp@2.0.0"],
                   "env": {"OPENCLAW_URL": "{url}", "OPENCLAW_GATEWAY_TOKEN": "{token}", "OPENCLAW_AGENT_ID": "{agent}"},
                   # Least privilege to start with: status and chat; the user can widen it. Every chat is approved.
                   "toolFilter": {"include": ["openclaw_status", "openclaw_instances", "openclaw_chat"]},
                   "requestTimeoutMs": 300000},
    },
    "openclaw-cli": {
        "name": "OpenClaw (its own command)",
        "about": "OpenClaw's own MCP server: runs 'openclaw mcp serve' on this computer. Needs OpenClaw installed "
                 "(npm install -g openclaw) and set up with 'openclaw onboard'. Atlas asks you before every call to it.",
        "fields": [],
        "config": {"command": "openclaw", "args": ["mcp", "serve"], "requestTimeoutMs": 300000},
    },
}


def preset_config(preset: str, values: dict[str, str]) -> dict[str, Any]:
    p = PRESETS.get(preset)
    if p is None:
        raise McpError(f"no preset called {preset!r}")
    filled: dict[str, str] = {}
    for f in p["fields"]:
        v = str(values.get(f["key"]) if values.get(f["key"]) is not None else f.get("default", "")).strip()
        if any(ch in v for ch in "\r\n\x00") or len(v) > 2000:
            raise McpError(f"{f['label']}: one line, please")
        if f["key"] == "url" and urlparse(v).scheme not in ("http", "https"):
            raise McpError(f"{f['label']} must start with http:// or https://")
        if f.get("secret") and not v:
            raise McpError(f"{f['label']} is needed")
        filled[f["key"]] = v

    def fill(x: Any) -> Any:
        if isinstance(x, str):
            return re.sub(r"\{(\w+)\}", lambda m: filled.get(m.group(1), m.group(0)), x)
        if isinstance(x, list):
            return [fill(i) for i in x]
        if isinstance(x, dict):
            return {k: fill(v) for k, v in x.items()}
        return x

    cfg = fill(p["config"])
    cfg["env"] = {k: v for k, v in cfg.get("env", {}).items() if v}  # leave out empty optional values
    return cfg


# --------------------------------------------------------------------------- tools


def build_mcp_tools(reg: McpRegistry) -> dict[str, Tool]:
    async def servers(a: dict[str, Any]) -> ToolResult:
        try:
            found = reg.servers()
        except McpError as exc:
            return ToolResult(False, str(exc), {})
        if not found:
            return ToolResult(True, f"No MCP servers are set up. The user can add them on the MCP page or in {reg.path}.",
                              {"servers": []})
        lines = [f"- {s.name} ({s.transport}: {s.url or s.command})" + ("" if s.enabled else " - switched off")
                 + (" - only some tools allowed" if s.include or s.exclude else "")
                 + (f" - last error: {reg.last_error[s.name][:200]}" if s.name in reg.last_error else "")
                 for s in found.values()]
        text = wrap_untrusted("mcp:servers", "\n".join(lines)).render()  # last errors are the servers' own words
        return ToolResult(True, "MCP servers:\n" + text, {"servers": [s.public() for s in found.values()]})

    async def tools(a: dict[str, Any]) -> ToolResult:
        name = a.get("server") or ""
        listed, hidden = await reg.visible_tools(name, fresh=bool(a.get("refresh")))
        lines = [f"- {t.get('name')}: {str(t.get('description') or '').strip()[:300]}\n  input: {json.dumps(t.get('inputSchema') or {})[:600]}"
                 for t in listed]
        text = f"Tools on {name} ({len(listed)}):\n" + "\n".join(lines)
        note = f"\n{hidden} more are hidden by the user's tool filter and cannot be called." if hidden else ""
        return ToolResult(True, wrap_untrusted(f"mcp:{name}", text).render() + note, {"tools": [t.get("name") for t in listed]})

    async def call(a: dict[str, Any]) -> ToolResult:
        name, tool = a.get("server") or "", a.get("tool") or ""
        args = a.get("arguments") or {}
        if not isinstance(args, dict):
            raise ToolError("arguments must be an object")
        text, is_error = await reg.call(name, tool, args)
        if len(text) > 30000:
            text = text[:30000] + "\n[cut: the answer was longer]"
        return ToolResult(not is_error, wrap_untrusted(f"mcp:{name}/{tool}", text or "(no text)").render(),
                          {"server": name, "tool": tool, "error": is_error})

    def _blocked(a: dict[str, Any], tool: str | None) -> ServerConfig | None:
        """The server, or None when the call will be refused without doing anything (no such server, switched off,
        or the tool filter says no): then there is nothing for the user to approve."""
        try:
            cfg = reg.get(a.get("server") or "")
        except (ToolError, McpError):
            return None
        if not cfg.enabled or (tool is not None and not cfg.allows(tool)):
            return None
        return cfg

    def tools_risk(a: dict[str, Any]) -> Risk:
        cfg = _blocked(a, None)
        if cfg is None:
            return Risk.READ
        return Risk.EXECUTE_SAFE if cfg.transport == "http" else Risk.EXECUTE  # starting a program always asks

    def call_risk(a: dict[str, Any]) -> Risk:
        return Risk.READ if _blocked(a, str(a.get("tool") or "")) is None else Risk.EXTERNAL  # every real call asks

    s = {"type": "string"}
    return {
        "mcp_servers": Tool("mcp_servers", "List the MCP servers the user connected Atlas to (tools from other apps).",
                            _obj({}, []), lambda a: Risk.READ, servers, "mcp"),
        "mcp_tools": Tool("mcp_tools", "List the tools one MCP server offers, with their inputs. Starting a local server "
                          "needs the user's approval.", _obj({"server": s, "refresh": {"type": "boolean"}}, ["server"]),
                          tools_risk, tools, "mcp"),
        "mcp_call": Tool("mcp_call", "Call one tool on an MCP server with its arguments. The user approves every call.",
                         _obj({"server": s, "tool": s, "arguments": {"type": "object"}}, ["server", "tool"]),
                         call_risk, call, "mcp"),
    }
