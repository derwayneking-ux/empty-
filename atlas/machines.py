"""Atlas and your other machines and programs (device ideas 50, A17, A48, A68, A183).

- Run an untrusted script in Windows Sandbox (A48): a throwaway Windows that is wiped when it closes. The script's
  folder is shared read-only and the sandbox has no network unless you allow it.
- Your own small model (A17): after training one on your exported examples (docs/train-your-own-model.md), Atlas
  adds the GGUF file to the local brain (Ollama) under a name you choose.
- Wake a computer (50): the Wake-on-LAN packet, sent from an Atlas that is awake (your always-on home base) to one
  that sleeps on the same network.
- Several machines, one Atlas (A183): an Atlas on another computer pairs with this one as a device and can then
  ask it things; the other computer's certificate is pinned when you add it.
- Join a meeting (A68): the meeting link of a calendar event (Teams, Zoom, Google Meet, Webex) opens in your browser.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape

import httpx

from . import builtin
from .config import write_private
from .security import Risk, wrap_untrusted
from .tools import Tool, ToolError, ToolResult

RUNNERS = {".ps1": "powershell -ExecutionPolicy Bypass -NoExit -File", ".bat": "cmd /k", ".cmd": "cmd /k",
           ".py": "cmd /k python", ".exe": "cmd /k"}
MEETING = re.compile(r"https://(?:[\w-]+\.)?(?:teams\.microsoft\.com|teams\.live\.com|zoom\.us|meet\.google\.com|"
                     r"[\w-]+\.webex\.com)/[^\s<>\"')]+", re.I)


# ---------------------------------------------------------------- Windows Sandbox
def sandbox_exe() -> str | None:
    if sys.platform != "win32":
        return None
    p = Path(r"C:\Windows\System32\WindowsSandbox.exe")
    return str(p) if p.exists() else shutil.which("WindowsSandbox.exe")


def wsb(folder: Path, script: str, network: bool) -> str:
    runner = RUNNERS[Path(script).suffix.lower()]
    inside = rf"C:\Users\WDAGUtilityAccount\Desktop\{folder.name}"
    return ("<Configuration>\n"
            f"  <Networking>{'Default' if network else 'Disable'}</Networking>\n"
            "  <ClipboardRedirection>Disable</ClipboardRedirection>\n"
            "  <PrinterRedirection>Disable</PrinterRedirection>\n"
            "  <MappedFolders><MappedFolder>\n"
            f"    <HostFolder>{escape(str(folder))}</HostFolder>\n"
            f"    <SandboxFolder>{escape(inside)}</SandboxFolder>\n"
            "    <ReadOnly>true</ReadOnly>\n"
            "  </MappedFolder></MappedFolders>\n"
            f"  <LogonCommand><Command>{escape(runner)} \"{escape(inside)}\\{escape(Path(script).name)}\"</Command></LogonCommand>\n"
            "</Configuration>\n")


# ---------------------------------------------------------------- Wake-on-LAN
def magic_packet(mac: str) -> bytes:
    hexes = re.sub(r"[^0-9a-fA-F]", "", mac)
    if len(hexes) != 12:
        raise ToolError("That is not a network card address (it looks like 3C:52:82:1A:2B:3C).")
    return b"\xff" * 6 + bytes.fromhex(hexes) * 16


def send_wake(mac: str, broadcast: str = "255.255.255.255", port: int = 9) -> None:
    pkt = magic_packet(mac)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.sendto(pkt, (broadcast, port))


# ---------------------------------------------------------------- other Atlas computers
class Peers:
    def __init__(self, path: Path):
        self.path = path

    def all(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def public(self) -> list[dict[str, Any]]:
        return [{k: v for k, v in p.items() if k not in ("token", "ca")} for p in self.all()]

    def get(self, name: str) -> dict[str, Any]:
        for p in self.all():
            if p["name"].lower() == name.strip().lower():
                return p
        raise ToolError(f"There is no computer called {name} (known: {', '.join(p['name'] for p in self.all()) or 'none'}).")

    def save(self, name: str, url: str, token: str, ca_pem: str, mac: str = "") -> dict[str, Any]:
        if not re.fullmatch(r"https://[\w.-]+:\d{2,5}/?", url.strip()):
            raise ToolError("Give the other Atlas's phone address, like https://192.168.1.20:8766/.")
        if "BEGIN CERTIFICATE" not in ca_pem:
            raise ToolError("That is not the other Atlas's certificate.")
        items = [p for p in self.all() if p["name"].lower() != name.strip().lower()]
        item = {"name": " ".join(name.split())[:40], "url": url.strip().rstrip("/"), "token": token.strip(),
                "ca": ca_pem, "mac": mac.strip()}
        items.append(item)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_private(self.path, json.dumps(items, indent=1))
        return {k: v for k, v in item.items() if k not in ("token", "ca")}


def _context(ca_pem: str, path: str) -> ssl.SSLContext:
    """A TLS context that trusts only the other Atlas's own certificate authority."""
    if "BEGIN CERTIFICATE" not in ca_pem:
        raise ToolError("That file is not the other Atlas's certificate (atlas-ca.crt).")
    try:
        return ssl.create_default_context(cafile=path)
    except (ssl.SSLError, OSError, ValueError) as exc:
        raise ToolError("That file is not the other Atlas's certificate (atlas-ca.crt).") from exc


async def peer_chat(peer: dict[str, Any], text: str, timeout: float = 600) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".crt", delete=False) as f:
        f.write(peer["ca"])
        ca_path = f.name
    try:
        ctx = _context(peer["ca"], ca_path)  # only the other Atlas's own authority is trusted
        async with httpx.AsyncClient(verify=ctx, timeout=timeout, trust_env=False, follow_redirects=False) as c:
            r = await c.post(peer["url"] + "/api/chat", json={"text": text},
                             headers={"authorization": f"Bearer {peer['token']}"})
    except httpx.HTTPError as exc:
        raise ToolError(f"{peer['name']} did not answer ({type(exc).__name__}). Is it on, with phone access turned on?") from exc
    finally:
        Path(ca_path).unlink(missing_ok=True)
    if r.status_code == 401:
        raise ToolError(f"{peer['name']} no longer knows this computer: pair it again.")
    if r.status_code != 200:
        raise ToolError(f"{peer['name']} answered with an error ({r.status_code}).")
    return str(r.json().get("answer", ""))


async def pair_with(url: str, ca_pem: str, code: str, name: str) -> str:
    """Pair this Atlas as a device of another Atlas (verified against that Atlas's own certificate) and return the key."""
    with tempfile.NamedTemporaryFile("w", suffix=".crt", delete=False) as f:
        f.write(ca_pem)
        ca_path = f.name
    try:
        ctx = _context(ca_pem, ca_path)
        async with httpx.AsyncClient(verify=ctx, timeout=30, trust_env=False, follow_redirects=False) as c:
            r = await c.post(url.rstrip("/") + "/pair", json={"code": code, "name": name, "kind": "computer"})
    except httpx.HTTPError as exc:
        raise ToolError(f"Could not reach {url} ({type(exc).__name__}): is phone access on there, and is this its "
                        "certificate?") from exc
    finally:
        Path(ca_path).unlink(missing_ok=True)
    if r.status_code != 200:
        raise ToolError("The other computer refused: " + str(r.json().get("detail", r.status_code))[:200])
    return r.json()["token"]


# ---------------------------------------------------------------- tools
def build_machine_tools(data: Path, calendar: Any, ollama_create: Callable[[str, Path], Any] | None = None) -> dict[str, Tool]:
    s_ = {"type": "string"}
    peers = Peers(data / "peers.json")

    def _obj(props: dict[str, Any], req: list[str]) -> dict[str, Any]:
        return {"type": "object", "properties": props, "required": req}

    async def sandbox(a):
        exe = sandbox_exe()
        if not exe:
            raise ToolError("Windows Sandbox is not available here. It needs Windows 10 or 11 Pro, Enterprise or "
                            "Education: turn it on under Windows Features ('Windows Sandbox'), restart, then ask again.")
        src = builtin.inside(str(a.get("path", "")))
        if not src.is_file() or src.suffix.lower() not in RUNNERS:
            raise ToolError("Give a script or program in Atlas's folder (.ps1, .bat, .cmd, .py or .exe).")
        box = Path(tempfile.mkdtemp(prefix="atlas-sandbox-"))
        share = box / "files"
        share.mkdir()
        shutil.copy2(src, share / src.name)
        conf = box / "run.wsb"
        conf.write_text(wsb(share, src.name, bool(a.get("network"))), encoding="utf-8")
        subprocess.Popen([exe, str(conf)], close_fds=True)
        return ToolResult(True, f"Opened Windows Sandbox running {src.name}" + (" with network" if a.get("network") else
                          ", with no network") + ". The script sees a read-only copy; everything it does is wiped when "
                          "you close the sandbox window.")

    async def model_import(a):
        src = builtin.inside(str(a.get("path", "")))
        name = str(a.get("name", "")).strip().lower()
        if not src.is_file() or src.suffix.lower() != ".gguf":
            raise ToolError("Give the .gguf model file in Atlas's folder (see docs/train-your-own-model.md).")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,40}(:[a-z0-9._-]{1,20})?", name):
            raise ToolError("Choose a short model name, like my-atlas or my-atlas:v1.")
        if ollama_create is None:
            raise ToolError("The local brain (Ollama) is not available.")
        await ollama_create(name, src)
        return ToolResult(True, f"Added your model as {name} to the local brain. Choose it in Settings (Local AI, model "
                          f"{name}) or test it first with Settings → Test this brain.")

    async def wake(a):
        mac = str(a.get("mac", "")).strip()
        if a.get("computer"):
            mac = peers.get(str(a["computer"])).get("mac") or mac
        if not mac:
            raise ToolError("Give the computer's network card address (MAC), or save it with that computer.")
        await asyncio.to_thread(send_wake, mac, str(a.get("broadcast") or "255.255.255.255"))
        return ToolResult(True, f"Sent the wake-up signal to {mac}. A computer set up for Wake-on-LAN (in its BIOS and "
                          "network card settings) starts in a few seconds.")

    async def add_peer(a):
        ca = str(a.get("certificate", ""))
        if not ca and a.get("certificate_file"):
            ca = builtin.inside(str(a["certificate_file"])).read_text(encoding="utf-8")
        p = peers.save(str(a.get("name", "")), str(a.get("url", "")), str(a.get("key", "")), ca, str(a.get("mac", "")))
        return ToolResult(True, f"Saved {p['name']} ({p['url']}). Ask it something with peer_ask.", p)

    async def pair_peer(a):
        cert = builtin.inside(str(a.get("certificate_file", "")))
        if not cert.is_file():
            raise ToolError("Save the other computer's certificate (its Settings → Phone and devices → Save the "
                            "certificate) into Atlas's folder first, and give its file name.")
        ca = cert.read_text(encoding="utf-8")
        me = socket.gethostname()[:40] or "Atlas"
        key = await pair_with(str(a.get("url", "")), ca, str(a.get("code", "")), f"Atlas on {me}")
        p = peers.save(str(a.get("name", "")), str(a.get("url", "")), key, ca, str(a.get("mac", "")))
        return ToolResult(True, f"Paired with {p['name']}. It lists this computer under its devices; ask it things "
                          "with peer_ask, or wake it with wake_computer.", p)

    async def ask_peer(a):
        p = peers.get(str(a.get("computer", "")))
        answer = await peer_chat(p, str(a.get("text", "")))
        return ToolResult(True, f"{p['name']} says:\n" + wrap_untrusted(f"Atlas on {p['name']}", answer).render())

    async def list_peers(a):
        ps = peers.public()
        return ToolResult(True, "\n".join(f"{p['name']}: {p['url']}" + (f" (wakes with {p['mac']})" if p.get("mac") else "")
                                          for p in ps) or "No other computers yet.", {"computers": ps})

    async def join(a):
        now = datetime.now()
        events = calendar.between(now - timedelta(hours=1), now + timedelta(hours=12))
        want = str(a.get("title", "")).lower()
        for e in sorted(events, key=lambda e: e["start"]):
            if want and want not in e["title"].lower():
                continue
            m = MEETING.search(" ".join(str(e.get(k, "")) for k in ("location", "note", "title")))
            if m:
                await asyncio.to_thread(webbrowser.open, m.group(0))
                return ToolResult(True, f"Opened the meeting link for \"{e['title']}\" ({e['start'][11:16]}).")
        raise ToolError("No meeting with a Teams, Zoom, Meet or Webex link in the calendar for the next 12 hours"
                        + (f" called {a['title']}" if want else "") + ".")

    return {
        "sandbox_run": Tool("sandbox_run", "Run a script or program from Atlas's folder inside Windows Sandbox, a "
                            "throwaway Windows that is wiped afterwards (for anything you do not fully trust).",
                            _obj({"path": s_, "network": {"type": "boolean"}}, ["path"]), lambda a: Risk.EXECUTE, sandbox),
        "local_model_import": Tool("local_model_import", "Add a model file (.gguf) the user trained to the local brain "
                                   "(Ollama) under a name.", _obj({"path": s_, "name": s_}, ["path", "name"]),
                                   lambda a: Risk.WRITE, model_import),
        "wake_computer": Tool("wake_computer", "Wake a sleeping computer on the home network (Wake-on-LAN), by its "
                              "network card address or a saved computer's name.",
                              _obj({"mac": s_, "computer": s_, "broadcast": s_}, []), lambda a: Risk.CONTROL, wake),
        "peer_add": Tool("peer_add", "Save another computer running Atlas (its phone address, the key it gave when this "
                         "Atlas paired with it, its certificate, and optionally its MAC to wake it).",
                         _obj({"name": s_, "url": s_, "key": s_, "certificate": s_, "certificate_file": s_, "mac": s_},
                              ["name", "url", "key"]), lambda a: Risk.WRITE, add_peer),
        "peer_pair": Tool("peer_pair", "Pair with Atlas on another of the user's computers: its phone address, the "
                          "6-digit code it shows, and its certificate file saved in Atlas's folder (optionally its MAC).",
                          _obj({"name": s_, "url": s_, "code": s_, "certificate_file": s_, "mac": s_},
                               ["name", "url", "code", "certificate_file"]), lambda a: Risk.WRITE, pair_peer),
        "peer_ask": Tool("peer_ask", "Ask Atlas on another of the user's computers to do or answer something.",
                         _obj({"computer": s_, "text": s_}, ["computer", "text"]), lambda a: Risk.EXTERNAL, ask_peer),
        "peer_list": Tool("peer_list", "List the user's other computers running Atlas.", _obj({}, []),
                          lambda a: Risk.READ, list_peers),
        "meeting_join": Tool("meeting_join", "Open the meeting link (Teams, Zoom, Meet, Webex) of the next calendar "
                             "event, or the one with this title.", _obj({"title": s_}, []), lambda a: Risk.CONTROL, join),
    }
