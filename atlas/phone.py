"""Atlas on your phone (ideas 41-49): a small, separate HTTPS server for paired devices, off until you turn it on.

It listens on your home network (and Tailscale, for away from home) with Atlas's own certificate (atlas.tlscerts),
answers only paired devices (atlas.devices) and only a short list of requests: chat, sharing a file or link to
Atlas, files Atlas sent to the phone, the media keys, and, only for devices you allowed, approving Atlas's requests
and seeing the screen. Everything else Atlas can do stays on this computer's own window. Anything risky asks first,
exactly as it does on the computer. Atlas never opens a port on your router: away from home, use Tailscale.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import io
import re
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from . import builtin, tlscerts
from .devices import Devices
from .tools import ToolError

UI = Path(__file__).resolve().parent / "ui"
MEDIA = ("play_pause", "next", "previous", "volume_up", "volume_down", "mute")
MAX_UPLOAD = 20 * 1024 * 1024
STATIC = {"/": ("phone.html", "text/html; charset=utf-8"), "/phone.js": ("phone.js", "text/javascript"),
          "/style.css": ("style.css", "text/css"), "/icon.png": ("icon.png", "image/png"),
          "/icon-192.png": ("icon-192.png", "image/png"), "/icon-512.png": ("icon-512.png", "image/png"),
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
          "/sw.js": ("sw.js", "text/javascript")}


class PairBody(BaseModel):
    code: str = Field(min_length=6, max_length=6)
    name: str = Field("My phone", max_length=60)
    kind: str = Field("phone", max_length=20)


class ChatBody(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


class DecideBody(BaseModel):
    allow: bool


class ControlBody(BaseModel):
    action: str = Field(max_length=20)


class UploadBody(BaseModel):
    name: str = Field("", max_length=200)
    text: str = Field("", max_length=20000)
    url: str = Field("", max_length=2000)
    data: str = Field("", max_length=MAX_UPLOAD * 4 // 3 + 16)  # base64 of the file, if any


def safe_name(name: str) -> str:
    name = re.sub(r"[^\w .()-]", "_", Path(name or "").name)[:120].strip(" .")
    return name or "shared"


def build_phone_app(devices: Devices, assistant: Any, audit: Callable[[str, dict], None],
                    hosts: Callable[[], set[str]], screenshot: Callable[[], dict[str, Any]],
                    ca_file: Callable[[], Path]) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    tries: dict[str, list[float]] = {}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if (request.headers.get("host") or "").lower() not in hosts():
            return JSONResponse({"detail": "Unknown address."}, status_code=403)
        if request.url.path.startswith("/api/"):
            auth = request.headers.get("authorization", "")
            device = devices.check(auth[7:] if auth.lower().startswith("bearer ") else None)
            if device is None:
                return JSONResponse({"detail": "This device is not paired with Atlas."}, status_code=401)
            request.state.device = device
        resp: Response = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; connect-src 'self'; "
            "manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    for route, (file, kind) in STATIC.items():
        def page(_file: str = file, _kind: str = kind) -> Response:
            return FileResponse(UI / _file, media_type=_kind)
        app.add_api_route(route, page, methods=["GET"])

    @app.get("/ca.crt")
    def ca() -> Response:
        """Atlas's own certificate authority, to install on the phone once (it is public: no secret in it)."""
        return FileResponse(ca_file(), media_type="application/x-x509-ca-cert", filename="atlas-ca.crt")

    @app.post("/pair")
    async def pair(body: PairBody, request: Request) -> dict[str, Any]:
        who = request.client.host if request.client else "?"
        recent = [t for t in tries.get(who, []) if time.time() - t < 600]
        if len(recent) >= 10:
            raise HTTPException(429, "Too many tries from this device. Wait ten minutes.")
        tries[who] = recent + [time.time()]
        try:
            device, token = devices.pair(body.code, body.name, body.kind)
        except ToolError as exc:
            audit("device.pair_refused", {"from": who})
            raise HTTPException(400, str(exc))
        audit("device.paired", {"id": device["id"], "name": device["name"], "from": who})
        return {"device": device, "token": token}

    @app.get("/api/me")
    def me(request: Request) -> dict[str, Any]:
        return request.state.device

    @app.post("/api/chat")
    async def chat(body: ChatBody, request: Request) -> dict[str, Any]:
        d = request.state.device
        audit("device.chat", {"device": d["name"]})
        try:
            r = await assistant.chat(body.text)
        except Exception as exc:  # noqa: BLE001 - the phone shows why
            raise HTTPException(503, str(exc)[:300])
        return {"answer": r.get("answer", ""), "tools": r.get("tools", [])}

    @app.get("/api/approvals")
    def approvals(request: Request) -> list[dict[str, Any]]:
        return assistant.pending() if request.state.device["can_approve"] else []

    @app.post("/api/approvals/{aid}")
    def decide(aid: str, body: DecideBody, request: Request) -> dict[str, Any]:
        d = request.state.device
        if not d["can_approve"]:
            raise HTTPException(403, "This device may not approve Atlas's requests. Turn it on in Settings on your computer.")
        if not assistant.decide(aid, body.allow):
            raise HTTPException(404, "That request is no longer waiting.")
        audit("device.decided", {"device": d["name"], "allow": body.allow})
        return {"ok": True}

    @app.post("/api/control")
    async def control(body: ControlBody, request: Request) -> dict[str, Any]:
        if body.action not in MEDIA:
            raise HTTPException(400, "Unknown button.")
        out, failed = await assistant.run_tool("media_control", {"action": body.action})
        audit("device.control", {"device": request.state.device["name"], "action": body.action})
        return {"ok": not failed, "note": out[:300]}

    @app.get("/api/screen")
    async def screen(request: Request) -> Response:
        d = request.state.device
        if not d["can_view_screen"]:
            raise HTTPException(403, "This device may not see the screen. Turn it on in Settings on your computer.")
        try:
            shot = await asyncio.to_thread(screenshot)
        except ToolError as exc:
            raise HTTPException(503, str(exc))
        from PIL import Image

        with Image.open(shot["path"]) as im:
            im.thumbnail((1280, 1280))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=70)
        audit("device.screen", {"device": d["name"]})
        return Response(buf.getvalue(), media_type="image/jpeg")

    @app.post("/api/upload")
    async def upload(body: UploadBody, request: Request) -> dict[str, Any]:
        """Share from the phone: a file, a link or text lands in Atlas's folder under "From phone"."""
        d = request.state.device
        folder = builtin.inside("From phone")
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H%M%S")
        saved = []
        if body.data:
            try:
                raw = base64.b64decode(body.data, validate=True)
            except (binascii.Error, ValueError):
                raise HTTPException(400, "The file did not arrive whole.")
            if len(raw) > MAX_UPLOAD:
                raise HTTPException(413, "Files up to 20 MB.")
            p = folder / f"{stamp} {safe_name(body.name)}"
            p.write_bytes(raw)
            saved.append(p)
        if body.text or body.url:
            p = folder / f"{stamp} note.txt"
            p.write_text("\n".join(x for x in (body.text, body.url) if x), encoding="utf-8")
            saved.append(p)
        if not saved:
            raise HTTPException(400, "Nothing was shared.")
        rel = [p.relative_to(builtin.workspace()).as_posix() for p in saved]
        audit("device.shared", {"device": d["name"], "files": rel})
        return {"saved": rel}

    @app.get("/api/files")
    def files() -> list[dict[str, Any]]:
        folder = builtin.inside("To phone")
        if not folder.is_dir():
            return []
        return [{"name": p.name, "bytes": p.stat().st_size} for p in sorted(folder.iterdir(), key=lambda p: -p.stat().st_mtime)
                if p.is_file()][:100]

    @app.get("/api/files/{name}")
    def file(name: str, request: Request) -> Response:
        folder = builtin.inside("To phone")
        p = folder / safe_name(name)
        if p.name != name or not p.is_file():
            raise HTTPException(404, "No such file.")
        audit("device.file", {"device": request.state.device["name"], "file": name})
        return FileResponse(p, filename=name)

    return app


class _Server:
    """uvicorn's server without taking over Ctrl+C: the main server owns that and stops this one."""

    def __init__(self, app: FastAPI, port: int, cert: str, key: str):
        import uvicorn

        class Quiet(uvicorn.Server):
            @contextlib.contextmanager
            def capture_signals(self):
                yield

        self.server = Quiet(uvicorn.Config(app, host="0.0.0.0", port=port, ssl_certfile=cert, ssl_keyfile=key,
                                           log_level="warning", log_config=None, timeout_graceful_shutdown=2))
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        self.task = asyncio.get_running_loop().create_task(self.server.serve())

    async def stop(self) -> None:
        self.server.should_exit = True
        if self.task:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.task, 5)


class PhoneAccess:
    def __init__(self, folder: Path, assistant: Any, audit: Callable[[str, dict], None],
                 screenshot: Callable[[], dict[str, Any]], port: Callable[[], int]):
        self.folder, self.assistant, self.audit, self.screenshot, self.port = folder, assistant, audit, screenshot, port
        self.devices = Devices(folder / "devices.json")
        self.tls = folder / "tls"
        self.server: _Server | None = None
        self.addresses: list[dict[str, str]] = []
        self.error = ""

    def hosts(self) -> set[str]:
        p = self.port()
        names = [a["ip"] for a in self.addresses] + tlscerts._names() + ["127.0.0.1"]
        return {f"{n}:{p}" for n in names} | ({n for n in names} if p == 443 else set())

    def urls(self) -> list[dict[str, str]]:
        p = self.port()
        return [{"url": f"https://{a['ip']}:{p}/", "kind": a["kind"]} for a in self.addresses]

    async def start(self) -> dict[str, Any]:
        if self.server:
            return self.status()
        self.addresses = await asyncio.to_thread(tlscerts.local_addresses)
        info = await asyncio.to_thread(tlscerts.ensure, self.tls, [a["ip"] for a in self.addresses])
        app = build_phone_app(self.devices, self.assistant, self.audit, self.hosts, self.screenshot,
                              lambda: self.tls / "ca.crt")
        self.server = _Server(app, self.port(), info["cert"], info["key"])
        self.server.start()
        await asyncio.sleep(0.3)
        if self.server.task and self.server.task.done():  # the port is taken, usually
            exc = self.server.task.exception() if not self.server.task.cancelled() else None
            self.error = f"Could not listen on port {self.port()}" + (f": {exc}" if exc else "") + "."
            self.server = None
        else:
            self.error = ""
            self.audit("phone.on", {"port": self.port(), "addresses": [a["ip"] for a in self.addresses]})
        return self.status()

    async def stop(self) -> dict[str, Any]:
        if self.server:
            await self.server.stop()
            self.server = None
            self.audit("phone.off", {})
        return self.status()

    def status(self) -> dict[str, Any]:
        out: dict[str, Any] = {"on": self.server is not None, "port": self.port(), "urls": self.urls() if self.server else [],
                               "devices": self.devices.all(), "error": self.error,
                               "code": self.devices.code if self.devices.code and time.time() < self.devices.code_until else None,
                               "tailscale": any(a["kind"] == "tailscale" for a in self.addresses)}
        if (self.tls / "ca.crt").exists():
            out["certificate"] = tlscerts.info(self.tls)
        return out
