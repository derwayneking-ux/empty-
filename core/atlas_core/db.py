"""SQLite persistence: runs, steps, approvals, audit log, conversations, settings."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    run_id TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    conversation_id TEXT REFERENCES conversations(id) ON DELETE SET NULL,
    objective TEXT NOT NULL,
    mode TEXT NOT NULL,
    autonomy TEXT NOT NULL,
    status TEXT NOT NULL,
    plan TEXT,
    state TEXT NOT NULL,
    result TEXT,
    error TEXT,
    verification TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    tool TEXT NOT NULL,
    arguments TEXT NOT NULL,
    risk TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at REAL NOT NULL,
    decided_at REAL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

RUN_JSON_FIELDS = ("plan", "state", "verification")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Database:
    """Small thread-safe wrapper. One connection, serialized with a lock."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- generic -----------------------------------------------------------
    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def query_one(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # -- kv ------------------------------------------------------------------
    def get_kv(self, key: str, default: Any = None) -> Any:
        row = self.query_one("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def set_kv(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )

    # -- conversations ---------------------------------------------------------
    def create_conversation(self, title: str) -> str:
        cid = new_id("conv")
        self.execute(
            "INSERT INTO conversations(id,title,created_at) VALUES(?,?,?)",
            (cid, title[:120], time.time()),
        )
        return cid

    def add_message(self, conversation_id: str, role: str, content: str, run_id: str | None = None) -> None:
        self.execute(
            "INSERT INTO messages(conversation_id,role,content,run_id,created_at) VALUES(?,?,?,?,?)",
            (conversation_id, role, content, run_id, time.time()),
        )

    def messages(self, conversation_id: str, limit: int = 200) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM (SELECT * FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?) ORDER BY id",
            (conversation_id, limit),
        )

    def conversations(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM conversations ORDER BY created_at DESC")

    # -- runs ------------------------------------------------------------------
    def create_run(self, **fields: Any) -> str:
        rid = new_id("run")
        now = time.time()
        self.execute(
            "INSERT INTO runs(id,conversation_id,objective,mode,autonomy,status,plan,state,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                rid,
                fields.get("conversation_id"),
                fields["objective"],
                fields["mode"],
                fields["autonomy"],
                fields.get("status", "queued"),
                json.dumps(fields.get("plan")),
                json.dumps(fields.get("state", {})),
                now,
                now,
            ),
        )
        return rid

    def update_run(self, run_id: str, **fields: Any) -> None:
        if not fields:
            return
        cols, vals = [], []
        for k, v in fields.items():
            cols.append(f"{k}=?")
            vals.append(json.dumps(v) if k in RUN_JSON_FIELDS else v)
        cols.append("updated_at=?")
        vals.append(time.time())
        vals.append(run_id)
        self.execute(f"UPDATE runs SET {', '.join(cols)} WHERE id=?", tuple(vals))

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.query_one("SELECT * FROM runs WHERE id=?", (run_id,))
        return _decode_run(row) if row else None

    def list_runs(self, limit: int = 50, statuses: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        if statuses:
            marks = ",".join("?" * len(statuses))
            rows = self.query(
                f"SELECT * FROM runs WHERE status IN ({marks}) ORDER BY created_at DESC LIMIT ?",
                (*statuses, limit),
            )
        else:
            rows = self.query("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,))
        return [_decode_run(r) for r in rows]

    def add_step(self, run_id: str, kind: str, summary: str, payload: Any) -> int:
        cur = self.execute(
            "INSERT INTO steps(run_id,kind,summary,payload,created_at) VALUES(?,?,?,?,?)",
            (run_id, kind, summary[:500], json.dumps(payload), time.time()),
        )
        return int(cur.lastrowid)

    def steps(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.query("SELECT * FROM steps WHERE run_id=? ORDER BY id", (run_id,))
        for r in rows:
            r["payload"] = json.loads(r["payload"])
        return rows

    # -- approvals --------------------------------------------------------------
    def create_approval(self, run_id: str, tool: str, arguments: dict, risk: str, reason: str) -> str:
        aid = new_id("appr")
        self.execute(
            "INSERT INTO approvals(id,run_id,tool,arguments,risk,reason,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (aid, run_id, tool, json.dumps(arguments), risk, reason, "pending", time.time()),
        )
        return aid

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        row = self.query_one("SELECT * FROM approvals WHERE id=?", (approval_id,))
        if row:
            row["arguments"] = json.loads(row["arguments"])
        return row

    def list_approvals(self, status: str | None = "pending") -> list[dict[str, Any]]:
        if status:
            rows = self.query("SELECT * FROM approvals WHERE status=? ORDER BY created_at", (status,))
        else:
            rows = self.query("SELECT * FROM approvals ORDER BY created_at DESC LIMIT 200")
        for r in rows:
            r["arguments"] = json.loads(r["arguments"])
        return rows

    def decide_approval(self, approval_id: str, status: str) -> None:
        self.execute(
            "UPDATE approvals SET status=?, decided_at=? WHERE id=? AND status='pending'",
            (status, time.time(), approval_id),
        )


def _decode_run(row: dict[str, Any]) -> dict[str, Any]:
    for k in RUN_JSON_FIELDS:
        if row.get(k) is not None:
            row[k] = json.loads(row[k])
    return row
