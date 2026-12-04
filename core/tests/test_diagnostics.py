"""Self-check: real database, real disk, real files; brains simulated."""

from pathlib import Path

from atlas_core import diagnostics


async def test_self_check_reports_each_part_with_fixes(make_engine):
    eng = make_engine()
    r = await eng.tools["self_check"].run({})
    names = {c["check"] for c in r.data["checks"]}
    assert {"AI brains", "Disk space", "Database", "Atlas's browser", "Audit log"} <= names
    db = next(c for c in r.data["checks"] if c["check"] == "Database")
    assert db["state"] == "ok" and "Integrity check: ok" in db["detail"]
    assert next(c for c in r.data["checks"] if c["check"] == "Audit log")["state"] == "ok"
    assert r.output.startswith("Self-check:")


async def test_a_tampered_activity_log_is_reported(make_engine):
    eng = make_engine()
    eng.audit.record("user", "x", {"a": 1})
    eng.audit.record("user", "y", {"a": 2})
    with eng.db._lock:  # noqa: SLF001 - simulate someone editing the log
        eng.db._conn.execute("UPDATE audit_log SET detail='{\"a\": 9}' WHERE action='x'")  # noqa: SLF001
        eng.db._conn.commit()  # noqa: SLF001
    r = await eng.tools["self_check"].run({})
    audit = next(c for c in r.data["checks"] if c["check"] == "Audit log")
    assert audit["state"] == "problem" and "BROKEN" in audit["detail"] and r.data["overall"] == "problem"


async def test_privacy_mode_without_a_local_brain_is_flagged(make_engine):
    eng = make_engine()
    eng.set_privacy(True)
    r = await eng.tools["self_check"].run({})
    row = next(c for c in r.data["checks"] if c["check"] == "Privacy Mode")
    assert row["state"] == "warning" and "can't answer" in row["detail"]


async def test_local_brain_that_is_not_running_is_explained(tmp_path):
    from atlas_core.config import Settings

    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "d"), "ASSISTANT_WORKSPACE": str(tmp_path / "w"),
                           "OLLAMA_MODEL": "qwen3:8b", "OLLAMA_BASE_URL": "http://127.0.0.1:9/v1"})
    rows = await diagnostics.check_local_brain(s)
    assert rows[0]["state"] == "problem" and "Start Ollama" in rows[0]["fix"]


async def test_export_removes_keys_and_personal_details(make_engine):
    eng = make_engine()
    log = Path(eng.s.data_dir) / "atlas.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    key = eng.s.secret_values()[0]
    log.write_text(f"started\nkey={key}\ncall to +1 868 555 1234 from me@example.com\ncard 4111 1111 1111 1111\n", encoding="utf-8")
    r = await eng.tools["export_diagnostics"].run({})
    text = Path(r.data["path"]).read_text(encoding="utf-8")
    assert "Self-check:" in text and "started" in text
    for leaked in (key, "me@example.com", "4111 1111 1111 1111", "555 1234"):
        assert leaked not in text, leaked
