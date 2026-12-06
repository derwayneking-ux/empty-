import base64
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from atlas.config import data_dir
from atlas.server import create_app

H = {"x-atlas-client": "1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    seen = {}

    async def look(png, question):
        seen["png"], seen["question"] = png, question
        return "A blue square."

    app.state.assistant.look = look
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        c.seen = seen
        yield c


def jpeg_with_location(w=2400, h=1800):
    img = Image.new("RGB", (w, h), (20, 40, 200))
    exif = Image.Exif()
    exif[0x8825] = {2: (51.0, 30.0, 0.0)}  # GPS info: where the picture was taken
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def test_a_picture_is_shrunk_stripped_and_sent_as_png(client):
    r = client.post("/api/camera/look", json={"image": jpeg_with_location(), "question": "  What is it? "}, headers=H)
    assert r.status_code == 200 and r.json() == {"answer": "A blue square.", "size": [1600, 1200]}
    sent = Image.open(io.BytesIO(client.seen["png"]))
    assert sent.format == "PNG" and sent.size == (1600, 1200) and client.seen["question"] == "What is it?"
    kept = list((data_dir() / "camera").iterdir())
    assert len(kept) == 1 and not Image.open(kept[0]).getexif()  # no location or other metadata kept
    t = client.get("/api/chat").json()["messages"]
    assert t[-2]["text"] == "📷 What is it?" and t[-1]["text"] == "A blue square."
    assert any(a["action"] == "camera.look" for a in client.get("/api/activity").json())
    # remembered: found again later by what was in it
    import asyncio

    found = asyncio.run(client.app.state.assistant.tools["pictures_find"].run({"query": "the blue square"})).output
    assert "A blue square." in found and f"camera/{kept[0].name}" in found
    assert client.post("/api/privacy/erase", json={"what": ["camera"]}, headers=H).status_code == 200
    assert not (data_dir() / "camera").exists() and not (data_dir() / "pictures.json").exists()


def test_anything_but_a_picture_is_refused(client):
    for image in ["data:text/html;base64,PGgxPmhpPC9oMT4=", "data:image/png;base64,bm90IGFuIGltYWdl",
                  "data:image/gif;base64," + base64.b64encode(b"GIF89a").decode(), "javascript:alert(1)" + "x" * 30]:
        r = client.post("/api/camera/look", json={"image": image}, headers=H)
        assert r.status_code in (400, 422), image
    gif = io.BytesIO()
    Image.new("RGB", (4, 4)).save(gif, "GIF")
    r = client.post("/api/camera/look", json={"image": "data:image/png;base64," + base64.b64encode(gif.getvalue()).decode()},
                    headers=H)
    assert r.status_code == 400  # a GIF dressed up as PNG
    assert "png" not in client.seen


def test_the_window_may_use_the_camera_but_nothing_else_may(client):
    pol = client.get("/", headers=H).headers["Permissions-Policy"]
    assert "camera=(self)" in pol and "geolocation=()" in pol and "usb=()" in pol


def test_every_kind_of_stored_data_can_be_erased_from_the_window():
    import re
    from pathlib import Path

    from atlas.server import ERASABLE

    html = (Path(__file__).parent.parent / "atlas" / "ui" / "index.html").read_text(encoding="utf-8")
    block = html[html.index('id="erase-what"'):]
    offered = set(re.findall(r'type="checkbox" value="([a-z_]+)"', block[:block.index("</div>")]))
    assert offered == set(ERASABLE)
