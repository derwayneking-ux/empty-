"""Atlas on the phone: Atlas's own certificate authority, pairing with one login per device, and the small set of
things a paired device may do, over real HTTPS that verifies against Atlas's certificate (no warning)."""

from __future__ import annotations

import asyncio
import base64
import io
import socket
import ssl

import httpx
import pytest
from cryptography import x509
from PIL import Image

from atlas import builtin, tlscerts
from atlas.devices import Devices
from atlas.phone import PhoneAccess
from atlas.tools import ToolError


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    (tmp_path / "ws").mkdir()
    return tmp_path


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_the_certificate_authority_can_only_vouch_for_private_addresses(dirs):
    folder = dirs / "tls"
    info = tlscerts.ensure(folder, ["192.168.1.20", "100.101.102.103"])
    ca = x509.load_pem_x509_certificate((folder / "ca.crt").read_bytes())
    nc = ca.extensions.get_extension_for_class(x509.NameConstraints)
    assert nc.critical and {str(n.value) for n in nc.value.permitted_subtrees} >= {"192.168.0.0/16", "100.64.0.0/10",
                                                                                    "local", "ts.net"}
    leaf = x509.load_pem_x509_certificates((folder / "server.crt").read_bytes())[0]
    leaf.verify_directly_issued_by(ca)
    ips = sorted(str(i) for i in leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
                 .get_values_for_type(x509.IPAddress))
    assert ips == ["100.101.102.103", "127.0.0.1", "192.168.1.20"]
    assert (leaf.not_valid_after_utc - leaf.not_valid_before_utc).days <= 398
    assert len(info["fingerprint"].split(":")) == 32
    before = (folder / "server.crt").read_bytes()
    tlscerts.ensure(folder, ["192.168.1.20", "100.101.102.103"])
    assert (folder / "server.crt").read_bytes() == before  # same addresses: kept
    tlscerts.ensure(folder, ["10.0.0.7"])
    assert (folder / "server.crt").read_bytes() != before  # new address: a new certificate, same authority
    assert x509.load_pem_x509_certificate((folder / "ca.crt").read_bytes()) == ca


def test_pairing_codes_work_once_and_wrong_tries_void_them(dirs):
    d = Devices(dirs / "devices.json")
    with pytest.raises(ToolError, match="no pairing code"):
        d.pair("123456", "x")
    code = d.new_code()["code"]
    for _ in range(4):
        with pytest.raises(ToolError, match="not right"):
            d.pair("000000" if code != "000000" else "111111", "x")
    device, token = d.pair(code, "Ann's phone")
    assert d.check(token)["name"] == "Ann's phone" and token not in (dirs / "devices.json").read_text()
    with pytest.raises(ToolError, match="no pairing code"):
        d.pair(code, "again")  # used once
    code = d.new_code()["code"]
    for _ in range(5):
        with pytest.raises(ToolError):
            d.pair("000000" if code != "000000" else "111111", "x")
    with pytest.raises(ToolError, match="no pairing code"):
        d.pair(code, "x")  # five wrong tries voided it
    d.remove(device["id"])
    assert d.check(token) is None


class FakeAssistant:
    def __init__(self):
        self.ran, self.decided = [], []

    async def chat(self, text):
        return {"answer": f"You said: {text}", "tools": []}

    def pending(self):
        return [{"id": "a1", "explain": "Save a file called x.txt."}]

    def decide(self, aid, allow):
        self.decided.append((aid, allow))
        return True

    async def run_tool(self, name, args):
        self.ran.append((name, args))
        return "Pressed.", False


def test_a_paired_phone_over_real_https(dirs, monkeypatch):
    monkeypatch.setattr(tlscerts, "local_addresses", lambda: [])
    port = free_port()
    shot = dirs / "shot.png"
    Image.new("RGB", (1920, 1080), "navy").save(shot)
    fake, log = FakeAssistant(), []

    async def go():
        phone = PhoneAccess(dirs / "data", fake, lambda a, d: log.append(a), lambda: {"path": str(shot)}, lambda: port)
        st = await phone.start()
        assert st["on"] and st["certificate"]["fingerprint"], st
        ctx = ssl.create_default_context(cafile=str(dirs / "data" / "tls" / "ca.crt"))  # trusts Atlas's authority only
        base = f"https://127.0.0.1:{port}"
        try:
            async with httpx.AsyncClient(verify=ctx, base_url=base, trust_env=False) as c:
                page = await c.get("/")
                assert page.status_code == 200 and "Pair this phone" in page.text
                assert "manifest" in page.text and (await c.get("/manifest.webmanifest")).json()["share_target"]
                assert (await c.get("/api/me")).status_code == 401
                assert (await c.get("/", headers={"host": "evil.example:1"})).status_code == 403
                assert (await c.post("/pair", json={"code": "123456", "name": "x"})).status_code == 400
                code = phone.devices.new_code()["code"]
                r = await c.post("/pair", json={"code": code, "name": "Test phone"})
                assert r.status_code == 200, r.text
                token, did = r.json()["token"], r.json()["device"]["id"]
                h = {"authorization": f"Bearer {token}"}
                assert (await c.get("/api/me", headers=h)).json()["name"] == "Test phone"
                assert (await c.post("/api/chat", headers=h, json={"text": "hi"})).json()["answer"] == "You said: hi"
                # least rights first: no approving, no screen
                assert (await c.get("/api/approvals", headers=h)).json() == []
                assert (await c.post("/api/approvals/a1", headers=h, json={"allow": True})).status_code == 403
                assert (await c.get("/api/screen", headers=h)).status_code == 403
                phone.devices.update(did, can_approve=True, can_view_screen=True)
                assert (await c.get("/api/approvals", headers=h)).json()[0]["id"] == "a1"
                assert (await c.post("/api/approvals/a1", headers=h, json={"allow": False})).status_code == 200
                scr = await c.get("/api/screen", headers=h)
                assert scr.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(scr.content)).width == 1280
                # the remote goes through Atlas's own tool (so its rules apply); other buttons are refused
                assert (await c.post("/api/control", headers=h, json={"action": "play_pause"})).json()["ok"]
                assert (await c.post("/api/control", headers=h, json={"action": "shutdown"})).status_code == 400
                # share from the phone, and files from the computer
                up = await c.post("/api/upload", headers=h, json={"name": "../../evil.txt", "data": base64.b64encode(b"hello").decode(),
                                                                  "url": "https://example.com/x"})
                saved = up.json()["saved"]
                assert all(s.startswith("From phone/") for s in saved) and any(s.endswith("evil.txt") for s in saved)
                (builtin.inside("To phone")).mkdir(parents=True)
                (builtin.inside("To phone") / "report.pdf").write_bytes(b"%PDF")
                assert (await c.get("/api/files", headers=h)).json()[0]["name"] == "report.pdf"
                assert (await c.get("/api/files/report.pdf", headers=h)).content == b"%PDF"
                assert (await c.get("/api/files/..%2Fsecret", headers=h)).status_code == 404
                phone.devices.remove(did)
                assert (await c.get("/api/me", headers=h)).status_code == 401
            with pytest.raises(httpx.ConnectError):  # a phone without Atlas's certificate is warned (not trusted)
                async with httpx.AsyncClient(base_url=base, trust_env=False) as c:
                    await c.get("/")
        finally:
            await phone.stop()
        return phone

    phone = asyncio.run(go())
    assert not phone.status()["on"]
    assert fake.decided == [("a1", False)] and fake.ran == [("media_control", {"action": "play_pause"})]
    assert {"device.paired", "device.chat", "device.screen", "device.shared", "phone.on", "phone.off"} <= set(log)


def test_phone_settings_from_the_window(dirs, monkeypatch):
    from fastapi.testclient import TestClient

    from atlas.server import create_app

    monkeypatch.setattr(tlscerts, "local_addresses", lambda: [{"ip": "192.168.1.50", "nic": "wifi", "kind": "home network"}])
    H = {"x-atlas-client": "1"}
    port = free_port()
    with TestClient(create_app(), base_url="http://127.0.0.1:8765") as c:
        assert c.get("/api/phone").json()["on"] is False
        assert c.post("/api/phone/pair", headers=H).status_code == 400  # off: no pairing
        st = c.post("/api/phone", headers=H, json={"on": True, "port": port}).json()
        assert st["on"] and st["urls"][0]["url"] == f"https://192.168.1.50:{port}/", st
        pr = c.post("/api/phone/pair", headers=H).json()
        assert len(pr["code"]) == 6 and pr["qr"].startswith("<svg") and c.get("/api/phone/ca.crt").status_code == 200
        assert c.post("/api/phone", json={"on": False}).status_code == 403  # only from Atlas's own window
        assert c.post("/api/phone", headers=H, json={"on": False}).json()["on"] is False
        assert c.get("/api/settings").json()["phone_access"] is False
