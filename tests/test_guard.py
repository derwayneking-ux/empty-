"""The independent watchdog: rules on the activity log, a separate process, and a key only it has."""

import json
import os
import socket
import subprocess
import sys
import threading
import time

from fastapi.testclient import TestClient

from atlas.guard import Guard

H = {"x-atlas-client": "1"}


def _write(log, *events):
    with open(log, "a", encoding="utf-8") as f:
        for action, detail in events:
            f.write(json.dumps({"at": time.time(), "action": action, "detail": detail}) + "\n")


def test_rules_on_the_log(tmp_path):
    log = tmp_path / "activity.log"
    _write(log, ("tool.run", {"tool": "email_send"}))  # before the watchdog started: not counted
    stopped = []
    g = Guard(log, stopped.append)
    _write(log, *[("tool.run", {"tool": "email_send"})] * 4)
    assert g.check() is None and stopped == []
    _write(log, ("tool.run", {"tool": "email_send"}))
    assert "several messages were being sent" in g.check()
    _write(log, *[("approval.denied", {"tool": "files_write"})] * 4, ("stop.unlocked", {}),
           *[("approval.denied", {"tool": "files_write"})] * 4)
    assert g.check() is None  # unlocking starts the count afresh
    with open(log, "ab") as f:  # half a line: read once it is complete
        f.write(b'{"at": 1, "action": "approval.denied", "detai')
    assert g.check() is None
    with open(log, "ab") as f:
        f.write(b'l": {}}\n')
    assert "kept asking after you said no" in g.check()
    log.write_text("")  # Atlas trimmed its log
    assert g.check() is None


def test_only_the_watchdog_key_stops_atlas(tmp_path, monkeypatch):
    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    app = create_app()
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        assert c.post("/api/guard/stop", headers=H, json={"why": "x"}).status_code == 403  # no watchdog yet
        app.state.guard_token = "k" * 32
        assert c.post("/api/guard/stop", headers={**H, "x-atlas-guard": "wrong"}, json={"why": "x"}).status_code == 403
        assert c.get("/api/health").json()["stopped"] is False
        r = c.post("/api/guard/stop", headers={**H, "x-atlas-guard": "k" * 32}, json={"why": "tools ran in a loop"})
        assert r.status_code == 200 and c.get("/api/health").json()["stopped"] is True
        assert any("independent watchdog saw that tools ran in a loop" in a["text"] for a in c.get("/api/alerts").json())


def test_a_real_watchdog_process_stops_a_running_atlas(tmp_path, monkeypatch):
    import uvicorn

    from atlas.server import create_app

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(port)
    app.state.guard_token = "t" * 32
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    with TestClient(app, base_url=f"http://127.0.0.1:{port}") as c:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        env = {**os.environ, "ATLAS_GUARD_TOKEN": "t" * 32, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        proc = subprocess.Popen([sys.executable, "-m", "atlas", "--guard", str(os.getpid()), str(port)], env=env)
        try:
            time.sleep(1.5)  # it starts reading from the end of the log
            log = tmp_path / "data" / "activity.log"
            _write(log, *[("tool.run", {"tool": "time_now"})] * 45)
            for _ in range(100):
                if c.get("/api/health").json()["stopped"]:
                    break
                time.sleep(0.1)
            assert c.get("/api/health").json()["stopped"] is True
            assert proc.poll() is None  # still watching
        finally:
            proc.kill()
            server.should_exit = True


def test_the_ai_cannot_end_the_watchdog(monkeypatch):
    import shutil

    import pytest

    from atlas import computer
    from atlas.tools import ToolError

    if not shutil.which("sleep"):
        pytest.skip("needs a sleep program")
    child = subprocess.Popen(["sleep", "30"])  # stands in for the watchdog: a process Atlas started
    try:
        monkeypatch.setattr(computer, "list_windows", lambda: [])
        with pytest.raises(ToolError, match="does not end itself or its watchdog"):
            computer.end_app("sleep")
        assert child.poll() is None
    finally:
        child.kill()
