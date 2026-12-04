"""'Look at my screen': on request only, one screenshot to the vision model, never while a password box shows."""

from fastapi.testclient import TestClient

from atlas_core.api import create_app
from atlas_core.computer import ComputerController
from atlas_core.providers.scripted import ScriptedProvider, reply

from fakes import FakeBackend

H = {"x-atlas-client": "1"}


def test_look_refuses_with_a_password_box_then_answers(settings):
    fake = FakeBackend()
    model = ScriptedProvider()
    app = create_app(settings, provider=model, computer=ComputerController(settings, backend=fake))
    with TestClient(app) as c:
        r = c.post("/api/look", json={"question": "what am I looking at?"}, headers=H).json()
        assert r["ok"] is False and "password" in r["answer"] and model.calls == []  # nothing was sent anywhere
        fake.focus_window("300")
        model.push(reply("You have Settings open, with Wi-Fi switched off."))
        r = c.post("/api/look", json={"question": "what am I looking at?"}, headers=H).json()
        assert r["ok"] and r["answer"].startswith("You have Settings open") and r["screenshot_id"]
        sent = model.calls[-1]["messages"][0]
        assert "what am I looking at?" in sent["content"] and sent.get("images")
        assert any(e["action"] == "screen.look" for e in c.get("/api/audit").json())
