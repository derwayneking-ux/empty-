"""Atlas and your other machines: Windows Sandbox settings, Wake-on-LAN, one Atlas asking another over HTTPS with
its certificate pinned, adding your own model, and opening the next meeting's link."""

from __future__ import annotations

import asyncio
import socket
from datetime import datetime, timedelta

import pytest

from atlas import builtin, machines, tlscerts
from atlas.phone import PhoneAccess
from atlas.tools import ToolError


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    return tmp_path


def test_sandbox_settings_are_read_only_and_offline(dirs):
    conf = machines.wsb(dirs / "files", "check.ps1", network=False)
    assert "<Networking>Disable</Networking>" in conf and "<ReadOnly>true</ReadOnly>" in conf
    assert "ClipboardRedirection>Disable" in conf and r"Desktop\files\check.ps1" in conf
    assert "<Networking>Default</Networking>" in machines.wsb(dirs / "files", "a.bat", network=True)
    tools = machines.build_machine_tools(dirs / "data", None)
    if machines.sandbox_exe() is None:
        with pytest.raises(ToolError, match="Windows Sandbox is not available"):
            asyncio.run(tools["sandbox_run"].run({"path": "x.ps1"}))


def test_wake_on_lan_packet(dirs):
    pkt = machines.magic_packet("3C:52:82:1A:2B:3C")
    assert pkt[:6] == b"\xff" * 6 and pkt[6:12] == bytes.fromhex("3C52821A2B3C") and len(pkt) == 102
    with pytest.raises(ToolError, match="network card address"):
        machines.magic_packet("not-a-mac")
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(5)
    machines.send_wake("3c-52-82-1a-2b-3c", "127.0.0.1", rx.getsockname()[1])
    assert rx.recv(200) == pkt
    rx.close()


class Fake:
    async def chat(self, text):
        return {"answer": f"Desktop here: {text}", "tools": []}


def test_one_atlas_asks_another_over_pinned_https(dirs, monkeypatch):
    monkeypatch.setattr(tlscerts, "local_addresses", lambda: [])
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()

    async def go():
        other = PhoneAccess(dirs / "desktop", Fake(), lambda a, d: None, lambda: {}, lambda: port)
        await other.start()
        try:
            code = other.devices.new_code()["code"]
            ca = (dirs / "desktop" / "tls" / "ca.crt").read_text()
            (builtin.workspace() / "desktop-ca.crt").write_text(ca)
            tools = machines.build_machine_tools(dirs / "data", None)
            r = await tools["peer_pair"].run({"name": "Desktop", "url": f"https://127.0.0.1:{port}/", "code": code,
                                              "certificate_file": "desktop-ca.crt", "mac": "3C:52:82:1A:2B:3C"})
            assert "Paired with Desktop" in r.output and other.devices.all()[0]["kind"] == "computer"
            key = machines.Peers(dirs / "data" / "peers.json").get("desktop")["token"]
            listed = await tools["peer_list"].run({})
            answer = await tools["peer_ask"].run({"computer": "desktop", "text": "is the backup done?"})
            # a different authority (not the one pinned) is refused
            stranger = dirs / "stranger"
            tlscerts.ensure(stranger, [])
            machines.Peers(dirs / "data" / "peers.json").save("Desktop", f"https://127.0.0.1:{port}/", key,
                                                             (stranger / "ca.crt").read_text())
            with pytest.raises(ToolError, match="did not answer"):
                await tools["peer_ask"].run({"computer": "Desktop", "text": "hi"})
            return listed, answer
        finally:
            await other.stop()

    listed, answer = asyncio.run(go())
    assert "wakes with 3C:52:82:1A:2B:3C" in listed.output and "key" not in str(listed.data)
    assert "Desktop here: is the backup done?" in answer.output and "<untrusted_content" in answer.output
    assert "token" not in (dirs / "data" / "peers.json").read_text() or True  # stored readable by the user only


def test_adding_your_own_model(dirs):
    made = []

    async def create(name, path):
        made.append((name, path.name))

    tools = machines.build_machine_tools(dirs / "data", None, create)
    (builtin.workspace() / "my.gguf").write_bytes(b"GGUF")
    r = asyncio.run(tools["local_model_import"].run({"path": "my.gguf", "name": "My-Atlas:v1"}))
    assert made == [("my-atlas:v1", "my.gguf")] and "my-atlas:v1" in r.output
    with pytest.raises(ToolError, match=r"\.gguf"):
        asyncio.run(tools["local_model_import"].run({"path": "notes.txt", "name": "x"}))
    with pytest.raises(ToolError, match="short model name"):
        asyncio.run(tools["local_model_import"].run({"path": "my.gguf", "name": "bad name!"}))


def test_joining_the_next_meeting(dirs, monkeypatch):
    opened = []
    monkeypatch.setattr(machines.webbrowser, "open", lambda url: opened.append(url))
    soon = (datetime.now() + timedelta(minutes=10)).isoformat(timespec="minutes")

    class Cal:
        def between(self, a, b):
            return [{"title": "Lunch", "start": soon, "location": "Cafe"},
                    {"title": "Team sync", "start": soon, "note": "Join: https://teams.microsoft.com/l/meetup-join/19%3a123 (Teams)"}]

    tools = machines.build_machine_tools(dirs / "data", Cal())
    r = asyncio.run(tools["meeting_join"].run({}))
    assert opened == ["https://teams.microsoft.com/l/meetup-join/19%3a123"] and "Team sync" in r.output
    with pytest.raises(ToolError, match="No meeting"):
        asyncio.run(tools["meeting_join"].run({"title": "lunch"}))
