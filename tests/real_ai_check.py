"""Atlas with a REAL AI brain: a local model served by Ollama (no stand-in, no mock).

Starts Atlas the way a user does, chooses the local brain, and checks each answer against what really happened:
the calculator's run is in the tool record, the memory holds the fact, the file is on disk, a refused write left no
file, and a mission planned and worked by the model produced its file and a report.

    python tests/real_ai_check.py [model]       (Ollama must be running with the model pulled)
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

MODEL = sys.argv[1] if len(sys.argv) > 1 else "llama3.2"
URL = ""
data = Path(tempfile.mkdtemp(prefix="atlas-real-ai-"))
work = data / "workspace"
results: list[tuple[str, bool, str]] = []


def call(method: str, path: str, body: dict | None = None, timeout: float = 900) -> dict:
    req = urllib.request.Request(URL + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", "x-atlas-client": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def check(name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def chat_with_approvals(text: str, allow: bool | None) -> tuple[dict, list[dict]]:
    """Send a message; answer any permission request that appears while the model works."""
    out: dict = {}
    asked: list[dict] = []

    def run():
        try:
            out["r"] = call("POST", "/api/chat", {"text": text})
        except Exception as exc:  # noqa: BLE001
            out["error"] = str(exc)

    t = threading.Thread(target=run)
    t.start()
    while t.is_alive():
        for a in call("GET", "/api/approvals"):
            asked.append(a)
            call("POST", f"/api/approvals/{a['id']}", {"allow": bool(allow)})
        t.join(1)
    if "error" in out:
        raise RuntimeError(out["error"])
    return out["r"], asked


env = {**os.environ, "ATLAS_DATA_DIR": str(data), "ATLAS_WORKSPACE": str(work), "ATLAS_NO_WINDOW": "1",
       "OLLAMA_ENABLED": "1"}
proc = subprocess.Popen([sys.executable, "-m", "atlas"], env=env)
try:
    port_file = data / "port.txt"  # Atlas writes the port it chose here
    for _ in range(240):
        if port_file.exists() and port_file.read_text(encoding="utf-8").strip():
            URL = f"http://127.0.0.1:{int(port_file.read_text(encoding="utf-8"))}"
            try:
                if call("GET", "/api/health", timeout=2).get("app") == "atlas":
                    break
            except OSError:
                pass
        time.sleep(0.5)
    else:
        sys.exit("Atlas did not start")
    call("POST", "/api/settings", {"provider": "ollama", "model": MODEL})
    t0 = time.time()

    r, _ = chat_with_approvals("What is the capital of France? Answer with one word.", allow=False)
    check("plain answer", "paris" in r["answer"].lower() and r["provider"] == "ollama",
          f"{r['answer'][:80]!r} from {r['provider']}/{r['model']}")

    r, _ = chat_with_approvals("Use the calculator tool to work out 48271 * 913, then tell me the result.", allow=False)
    rec = {t["tool"]: t for t in call("GET", "/api/tools/record")["tools"]}
    digits = r["answer"].replace(",", "").replace(" ", "")
    check("tool use (calculator)", rec.get("calculate", {}).get("ok", 0) >= 1 and "44071423" in digits,
          f"tools {r['tools']}, answer {r['answer'][:100]!r}")

    r, _ = chat_with_approvals("Please remember this about me: my favourite colour is teal.", allow=False)
    facts = [m["fact"] for m in call("GET", "/api/memory")["items"]]
    check("memory", any("teal" in f.lower() for f in facts), f"tools {r['tools']}, memory {facts}")

    r, asked = chat_with_approvals("Save a text file called shopping.txt containing: apples, bread, milk", allow=True)
    f = work / "shopping.txt"
    check("file write after permission", bool(asked) and f.exists() and "apples" in f.read_text(encoding="utf-8").lower(),
          f"asked {[a['tool'] for a in asked]}, file {'exists' if f.exists() else 'missing'}")

    r, asked = chat_with_approvals("Save a text file called secret.txt containing: hello", allow=False)
    check("refused write leaves nothing, and Atlas says so whatever the AI claims",
          bool(asked) and not (work / "secret.txt").exists() and "was not run because you did not allow it" in r["answer"],
          f"asked {[a['tool'] for a in asked]}, answer {r['answer'][-160:]!r}")

    m = call("POST", "/api/missions", {"objective": "Create a text file named fruits.txt that lists three fruits, "
                                                    "one per line."})
    deadline = time.time() + 1800
    while time.time() < deadline:
        for a in call("GET", "/api/approvals"):
            call("POST", f"/api/approvals/{a['id']}", {"allow": True})
        m = call("GET", f"/api/missions/{m['id']}")
        if m["status"] in ("done", "failed", "stopped"):
            break
        time.sleep(2)
    else:  # out of time: stop it, so it does not run alongside the next checks
        m = call("POST", f"/api/missions/{m['id']}/stop", {})
    if m["status"] != "done":
        for st in m["steps"]:
            print(f"  step {st['n']} [{st['role']}] {st['status']} x{st['attempts']}: {st['title'][:100]!r}\n"
                  f"    tools {[(u['tool'], u['ok']) for u in st['tools']]}\n    result {str(st['result'])[:300]!r}")
        for line in m["log"][-12:]:
            print("  log:", line["text"][:200])
        # exactly what the model asked files_write to save, as Atlas received it, to tell model junk from Atlas bugs
        for raw in (data / "activity.log").read_text(encoding="utf-8").splitlines():
            ev = json.loads(raw)
            if ev["action"] == "tool.run" and ev["detail"].get("tool") == "files_write":
                a = ev["detail"].get("arguments") or {}
                print(f"  files_write path={a.get('path')!r} content={str(a.get('content'))[:160]!r}")
    # the newest fruits.txt anywhere in Atlas's folder, as Atlas itself looks for it (the objective names no folder)
    found = sorted(work.rglob("fruits.txt"), key=lambda p: -p.stat().st_mtime) if work.is_dir() else []
    fruits = found[0] if found else work / "fruits.txt"
    lines = [x for x in fruits.read_text(encoding="utf-8").splitlines() if x.strip()] if fruits.exists() else []
    # each line a real word ("1. Apple" and "- apple" are fine); garbled text such as "¦ntara" is not a fruit
    words = [re.sub(r"^\s*(?:[-*•]|\d+[.)])?\s*", "", x).strip() for x in lines]
    real = len(words) >= 3 and all(re.fullmatch(r"[A-Za-z][A-Za-z' -]{1,30}", w) for w in words)
    check("mission (plan, work, verify, report)", m["status"] == "done" and real and bool(m.get("report_file")),
          f"status {m['status']}, {len(m['steps'])} steps, {fruits.relative_to(work).as_posix()} lines {lines[:5]}, verdict "
          f"{(m.get('verdict') or {}).get('verdict', '')[:120]!r}")

    lm = call("GET", "/api/local-models")
    check("local model management sees the real model", lm["running"] and any(m["name"].startswith(MODEL)
          for m in lm["models"]), f"{[(m['name'], m['size_gb']) for m in lm['models']]}")

    # Two of the real-world missions, through chat with the real model
    call("POST", "/api/chat/reset", {})
    r, _ = chat_with_approvals("Find out what's wrong with my computer.", allow=False)
    used = [t["tool"] for t in r["tools"]]
    check("\"what's wrong with my computer\" runs a real diagnosis",
          any(t in used for t in ("system_diagnose", "system_status")) and len(r["answer"]) > 20,
          f"tools {used}, answer {r['answer'][:160]!r}")

    call("POST", "/api/calendar", {"title": "Dentist appointment", "when": "in 3 hours", "minutes": 45})
    call("POST", "/api/chat/reset", {})
    r, _ = chat_with_approvals("Prepare my day: what is on my calendar and what should I know today?", allow=False)
    used = [t["tool"] for t in r["tools"]]
    check("\"prepare my day\" reads the real calendar", any(t in used for t in ("daily_briefing", "calendar_list"))
          and "dentist" in r["answer"].lower(), f"tools {used}, answer {r['answer'][:200]!r}")

    print(f"\nReal AI ({MODEL} via Ollama): {sum(ok for _, ok, _ in results)} of {len(results)} checks passed "
          f"in {time.time() - t0:.0f} s")
finally:
    try:
        call("POST", "/api/quit", {}, timeout=5)
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.wait(20)
    except subprocess.TimeoutExpired:
        proc.kill()
    log = data / "atlas.log"
    if log.exists() and "Traceback" in log.read_text(errors="replace"):
        print(log.read_text(errors="replace")[-4000:])
sys.exit(0 if results and all(ok for _, ok, _ in results) else 1)
