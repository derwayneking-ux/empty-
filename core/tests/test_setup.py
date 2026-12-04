"""First-run setup from the app: the key is checked, saved to the user's settings file (never the
program) and used at once; the app can be stopped from its own window; place search for the Earth view."""

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas_core import api as api_mod
from atlas_core.api import create_app
from atlas_core.config import Settings
from atlas_core.launcher import main, parse_env, save_settings

H = {"x-atlas-client": "1"}


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """A core with no keys at all, as on a new computer."""
    env = tmp_path / "atlas.env"
    env.write_text("# Atlas settings\nGROQ_API_KEY=\nASSISTANT_NAME=Atlas\n")
    monkeypatch.setenv("ATLAS_SETTINGS_FILE", str(env))
    ws = tmp_path / "ws"
    ws.mkdir()
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "data"), "ASSISTANT_WORKSPACE": str(ws)})
    return s, env


def test_save_settings_updates_in_place_and_keeps_comments(tmp_path):
    p = tmp_path / "a.env"
    p.write_text("# keep me\nGROQ_API_KEY=\nOTHER=1\n")
    save_settings(p, {"GROQ_API_KEY": "gsk_abc", "NEW_ONE": "x"})
    text = p.read_text()
    assert text.startswith("# keep me\n") and parse_env(text) == {"GROQ_API_KEY": "gsk_abc", "OTHER": "1", "NEW_ONE": "x"}
    with pytest.raises(ValueError):
        save_settings(p, {"GROQ_API_KEY": "a\nEVIL=1"})


def test_welcome_setup_saves_key_and_uses_it_without_restart(fresh, monkeypatch):
    s, env = fresh
    seen = {}

    async def fake_verify(cfg, key):
        seen["key"] = key
        return True, "Key accepted."

    monkeypatch.setattr(api_mod, "verify_key", fake_verify)
    with TestClient(create_app(s)) as c:
        assert c.get("/api/setup").json()["needs_key"] is True
        assert c.get("/api/health").json()["llm_configured"] is False
        r = c.post("/api/setup", json={"provider": "groq", "api_key": " gsk_freshkey1234567890 ", "user_name": "79"}, headers=H)
        assert r.status_code == 200 and r.json()["verified"] is True
        assert seen["key"] == "gsk_freshkey1234567890"
        h = c.get("/api/health").json()
        assert h["llm_configured"] and h["stt_configured"] and h["user_name"] == "79"
        assert "gsk_freshkey" not in str(h)  # the key is never echoed back
        assert c.get("/api/setup").json()["needs_key"] is False
    assert parse_env(env.read_text())["GROQ_API_KEY"] == "gsk_freshkey1234567890"


def test_refused_key_is_not_saved(fresh, monkeypatch):
    s, env = fresh

    async def refuse(cfg, key):
        return False, "The provider refused this key."

    monkeypatch.setattr(api_mod, "verify_key", refuse)
    with TestClient(create_app(s)) as c:
        r = c.post("/api/setup", json={"provider": "groq", "api_key": "gsk_wrongwrongwrong"}, headers=H)
        assert r.status_code == 400 and "refused" in r.json()["detail"]
        assert c.post("/api/setup", json={"provider": "groq", "api_key": "two words here"}, headers=H).status_code == 400
        assert c.get("/api/setup").json()["needs_key"] is True
    assert "gsk_wrong" not in env.read_text()


async def test_verify_key_reads_provider_answer(monkeypatch):
    s = Settings.from_env({})
    real = httpx.AsyncClient

    def client(code):
        return lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(code, json={})), **kw)

    monkeypatch.setattr(httpx, "AsyncClient", client(401))
    assert (await api_mod.verify_key(s.providers["groq"], "k"))[0] is False
    monkeypatch.setattr(httpx, "AsyncClient", client(200))
    assert (await api_mod.verify_key(s.providers["groq"], "k"))[0] is True
    assert (await api_mod.verify_key(s.providers["meta"], "k"))[0] is None


def test_quit_needs_the_app_server_and_stops_it(fresh):
    s, _ = fresh
    app = create_app(s)

    class FakeServer:
        should_exit = False

    with TestClient(app) as c:
        assert c.post("/api/quit", headers=H).status_code == 501
        app.state.server = FakeServer()
        assert c.post("/api/quit", headers=H).json()["ok"]
        assert c.post("/api/quit").status_code == 403  # pages on other sites cannot stop it
        import time

        time.sleep(0.5)
        assert app.state.server.should_exit is True


def test_launcher_stop_when_not_running(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("ASSISTANT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("atlas_core.launcher.PORT", 1)
    monkeypatch.setattr("atlas_core.launcher.stop_running", lambda port=1: False)
    main(["--stop"])
    assert "not running" in capsys.readouterr().out


def test_stop_ends_leftover_processes_in_the_atlas_folder_only(tmp_path):
    """REAL processes: a copy of `sleep` inside a fake Atlas folder is ended; an identical one outside it is not."""
    import shutil
    import subprocess

    from atlas_core.launcher import stop_leftovers

    import sys

    inside, outside = tmp_path / "Atlas", tmp_path / "Other"
    inside.mkdir()
    outside.mkdir()
    if sys.platform == "win32":  # a copied ping.exe (needs no DLLs beside it) stands in for node.exe
        src, ext, cmd = r"C:\Windows\System32\PING.EXE", ".exe", ["-n", "60", "127.0.0.1"]
    else:
        src, ext, cmd = shutil.which("sleep"), "", ["60"]
    # On Linux the copy keeps the name "sleep": some systems' sleep is a multi-call binary that goes by its own name.
    name = f"node{ext}" if sys.platform == "win32" else "sleep"
    a = shutil.copy(src, inside / name)
    b = shutil.copy(src, outside / name)
    pa = subprocess.Popen([a, *cmd], stdout=subprocess.DEVNULL)
    pb = subprocess.Popen([b, *cmd], stdout=subprocess.DEVNULL)
    try:
        names = stop_leftovers(inside)
        assert names == [name] and pa.wait(timeout=10) is not None and pb.poll() is None
    finally:
        pb.kill()
        pa.kill()


def test_uvicorn_shutdown_is_bounded():
    import inspect

    from atlas_core import launcher

    assert "timeout_graceful_shutdown=5" in inspect.getsource(launcher.main)


def test_geo_search_shapes_results(fresh, monkeypatch):
    s, _ = fresh
    real = httpx.AsyncClient
    payload = [{"display_name": "New York, United States", "lat": "40.71", "lon": "-74.0", "boundingbox": ["40.4", "40.9", "-74.2", "-73.7"], "type": "city"}]

    def handler(req):
        assert req.url.host == "nominatim.openstreetmap.org" and req.url.params["q"] == "New York"
        assert req.headers["user-agent"].startswith("Atlas-desktop/")
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    with TestClient(create_app(s)) as c:
        got = c.get("/api/geo/search", params={"q": "New York"}).json()
    assert got == [{"name": "New York, United States", "lat": 40.71, "lon": -74.0, "bbox": [40.4, 40.9, -74.2, -73.7], "kind": "city"}]


async def test_openrouter_and_llmgateway_keys_are_checked_on_their_key_endpoint(monkeypatch):
    s = Settings.from_env({})
    real = httpx.AsyncClient
    paths = []

    def handler(req):
        paths.append(req.url.host + req.url.path)
        return httpx.Response(401, json={})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    assert (await api_mod.verify_key(s.providers["openrouter"], "k"))[0] is False
    assert (await api_mod.verify_key(s.providers["llmgateway"], "k"))[0] is False
    assert paths == ["openrouter.ai/api/v1/key", "api.llmgateway.io/v1/key"]


def test_gemini_key_can_be_added_as_a_second_brain(fresh, monkeypatch):
    s, env = fresh

    async def ok(cfg, key):
        assert cfg.base_url.startswith("https://generativelanguage.googleapis.com/")
        return True, "Key accepted."

    monkeypatch.setattr(api_mod, "verify_key", ok)
    with TestClient(create_app(s)) as c:
        r = c.post("/api/setup", json={"provider": "gemini", "api_key": "AIzaTestKey1234567890"}, headers=H)
        assert r.status_code == 200 and "gemini" in c.get("/api/setup").json()["configured"]
    assert parse_env(env.read_text())["GEMINI_API_KEY"] == "AIzaTestKey1234567890"


def test_local_ollama_brain_is_checked_before_it_is_saved(fresh, monkeypatch):
    """REAL connection attempt to a port where nothing runs: Atlas says Ollama isn't running and saves nothing."""
    s, env = fresh
    s.providers["ollama"].base_url = "http://127.0.0.1:9/v1"
    with TestClient(create_app(s)) as c:
        r = c.post("/api/setup/ollama", json={"model": "qwen3:4b"}, headers=H)
        assert r.status_code == 400 and "isn't running" in r.json()["detail"]
        assert "OLLAMA_MODEL" not in parse_env(env.read_text())
        off = c.post("/api/setup/ollama", json={"model": ""}, headers=H)
        assert off.status_code == 200 and "off" in off.json()["message"]


def test_stop_never_lets_an_error_escape(capsys, monkeypatch):
    """The packaged app has no console: an escaped error opens a hidden message box and the installer waits forever."""
    from atlas_core import launcher

    def boom(**_):
        raise RuntimeError("process list unavailable")

    monkeypatch.setattr(launcher, "stop_and_wait", boom)
    assert launcher.run_stop(limit=30) == 1
    assert "failed: RuntimeError: process list unavailable" in capsys.readouterr().out


def test_stop_gives_up_on_its_own_when_something_hangs(tmp_path):
    """REAL process: a --stop whose work never finishes still exits by its time limit, so the installer can carry on."""
    import subprocess
    import sys
    import time
    from pathlib import Path

    core = Path(__file__).resolve().parents[1]
    code = ("import time, atlas_core.launcher as L\n"
            "L.stop_and_wait = lambda **_: time.sleep(600)\n"
            "raise SystemExit(L.run_stop(limit=2))\n")
    t = time.monotonic()
    r = subprocess.run([sys.executable, "-c", code], cwd=core, capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and time.monotonic() - t < 30
    assert "giving up" in r.stdout
