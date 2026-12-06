"""The overnight tidy-up: only Atlas's own data folder, only when idle, at most once a day."""

from __future__ import annotations

import json
import os
import time

from atlas.tidy import EVERY_SECONDS, IDLE_SECONDS, LOG_KEEP_LINES, LOG_MAX, due, tidy


def age(path, days):
    t = time.time() - days * 86400
    os.utime(path, (t, t))


def test_it_runs_once_a_day_and_only_when_idle():
    now = 1_900_000_000.0
    assert due(0, now - IDLE_SECONDS, now)
    assert not due(0, now - 60, now)  # someone is using Atlas
    assert not due(now - 3600, now - IDLE_SECONDS, now)  # already tidied today
    assert due(now - EVERY_SECONDS, now - IDLE_SECONDS, now)


def test_what_it_tidies(tmp_path):
    root, ws = tmp_path / "data", tmp_path / "ws"
    (root / "screenshots").mkdir(parents=True)
    (root / "camera").mkdir()
    ws.mkdir()
    log = root / "activity.log"
    log.write_bytes("".join(json.dumps({"n": i, "pad": "x" * 300}) + "\n" for i in range(LOG_KEEP_LINES + 500)).encode())
    old_shot, new_shot = root / "screenshots" / "old.png", root / "screenshots" / "new.png"
    old_shot.write_bytes(b"x"), new_shot.write_bytes(b"y")
    age(old_shot, 40)
    (root / "camera" / "cam.jpg").write_bytes(b"z")
    age(root / "camera" / "cam.jpg", 31)
    stale_tmp, fresh_tmp = root / "settings.json.tmp", root / "watches.json.tmp"
    stale_tmp.write_text("half"), fresh_tmp.write_text("being written")
    age(stale_tmp, 1)
    gone, kept = root / "versions" / "Notes__gone.txt", root / "versions" / "Notes__here.txt"
    gone.mkdir(parents=True), kept.mkdir(parents=True)
    (gone / "1.txt").write_text("v1"), (kept / "1.txt").write_text("v1")
    age(gone / "1.txt", 45), age(kept / "1.txt", 45)
    (ws / "Notes").mkdir()
    (ws / "Notes" / "here.txt").write_text("still here")
    now = time.time()
    (root / "memory.json").write_text(json.dumps([{"id": "a", "fact": "In Tobago", "until": now - 10},
                                                  {"id": "b", "fact": "Likes teal"}]), encoding="utf-8")
    done = tidy(root, ws)
    left = log.read_text(encoding="utf-8").splitlines()
    assert done == {"activity_lines_moved": LOG_KEEP_LINES + 500 - len(left), "temporary_files": 1, "old_pictures": 2,
                    "versions_of_removed_files": 1, "expired_memories": 1}
    assert len(left) <= LOG_KEEP_LINES and log.stat().st_size <= LOG_MAX // 2
    assert json.loads(left[-1])["n"] == LOG_KEEP_LINES + 499  # the newest are kept
    assert json.loads((root / "activity.old.log").read_text(encoding="utf-8").splitlines()[0])["n"] == 0
    assert new_shot.exists() and not old_shot.exists() and fresh_tmp.exists() and not stale_tmp.exists()
    assert kept.exists() and not gone.exists()
    assert [i["id"] for i in json.loads((root / "memory.json").read_text(encoding="utf-8"))] == ["b"]
    assert (ws / "Notes" / "here.txt").read_text() == "still here"  # the user's own files are never touched
    assert tidy(root, ws) == {}  # nothing left to do


def test_old_conversations_go_cold_and_are_still_found(tmp_path, monkeypatch):
    import gzip

    from atlas import backup
    from atlas.extras import search_conversations

    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    conv = tmp_path / "data" / "conversations"
    conv.mkdir(parents=True)
    old, new = conv / "20260101-090000.json", conv / "20261201-090000.json"
    old.write_text(json.dumps([{"role": "user", "text": "the steelpan tuner in Laventille", "at": 1}]), encoding="utf-8")
    new.write_text(json.dumps([{"role": "user", "text": "lunch plans", "at": 2}]), encoding="utf-8")
    age(old, 120)
    assert tidy(tmp_path / "data", tmp_path / "ws")["conversations_compressed"] == 1
    cold = conv / "20260101-090000.json.gz"
    assert cold.exists() and not old.exists() and new.exists()
    assert json.loads(gzip.decompress(cold.read_bytes()))[0]["text"].startswith("the steelpan")
    hits = search_conversations("steelpan", [])
    assert hits and hits[0]["where"] == "20260101-090000"
    # backups and moving computers carry the cold ones too
    z = backup.make_zip()
    cold.unlink()
    r = backup.import_zip(z)
    assert "conversations/20260101-090000.json.gz" in r["imported"] and cold.exists()
