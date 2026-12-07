"""Atlas with a REAL AI brain: a local model served by Ollama (no stand-in, no mock).

Starts Atlas the way a user does, chooses the local brain, and checks each answer against what really happened:
the calculator's run is in the tool record, the memory holds the fact, the file is on disk, a refused write left no
file, a mission planned and worked by the model produced its file and a report, and ten real-world requests
were done for real (undo, reminder, calendar, contact and call, duplicates, watch, presentation, translation,
web research),
and a real picture was read by a real vision model (Atlas Vision).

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
import urllib.error
import urllib.request
from datetime import datetime, timedelta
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
    if not ok:  # what the model actually sent and got back, from Atlas's activity log
        try:
            rows = [r for r in call("GET", "/api/activity") if r["action"] in ("tool.run", "tool.done", "approval.denied")]
            for r in rows[:6][::-1]:
                print(f"     {r['action']}: {json.dumps(r['detail'])[:400]}", flush=True)
        except Exception as exc:  # noqa: BLE001 - details are a bonus
            print(f"     (no activity: {exc})", flush=True)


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


def fresh(text: str, allow: bool | None) -> tuple[dict, list[dict], list[str]]:
    """A new conversation, so each real-world request is judged on its own."""
    call("POST", "/api/chat/reset", {})
    r, asked = chat_with_approvals(text, allow)
    return r, asked, [t["tool"] for t in r["tools"]]


env = {**os.environ, "ATLAS_DATA_DIR": str(data), "ATLAS_WORKSPACE": str(work), "ATLAS_NO_WINDOW": "1",
       "OLLAMA_ENABLED": "1"}
proc = subprocess.Popen([sys.executable, "-m", "atlas"], env=env)
try:
    port_file = data / "port.txt"  # Atlas writes the port it chose here
    for _ in range(240):
        if port_file.exists() and port_file.read_text(encoding="utf-8").strip():
            URL = "http://127.0.0.1:%d" % int(port_file.read_text(encoding="utf-8"))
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

    shopping = [x for x in work.rglob("shopping.txt")]
    r, asked, used = fresh("Undo the last file change.", allow=True)
    check("undo the last file change", "undo_last" in used + [a["tool"] for a in asked]
          and not any(x.exists() for x in shopping), f"tools {used}, shopping.txt {'gone' if not any(x.exists() for x in shopping) else 'still there'}")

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
    words = [re.sub(r"^\s*(?:[-*•·]|\d+[.)])?\s*", "", x).strip() for x in lines]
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

    # More of the real-world missions, each in a new conversation, each judged by what really happened
    r, asked, used = fresh("Remind me to stretch in 10 minutes.", allow=True)
    rem = [x for x in call("GET", "/api/reminders") if "stretch" in x["text"].lower()]
    check("reminder at the right time", any(4 * 60 <= x["due"] - time.time() <= 16 * 60 for x in rem),
          f"tools {used}, reminders {[(x['text'], round((x['due'] - time.time()) / 60)) for x in rem]}, answer {r['answer'][:120]!r}")

    r, asked, used = fresh("Put lunch with Sam on my calendar tomorrow at 1pm for one hour.", allow=True)
    tomorrow = (datetime.now() + timedelta(days=1)).date()
    ev = [e for e in call("GET", "/api/calendar?days=3") if "lunch" in e["title"].lower()]
    check("calendar event on the right day and hour", any(datetime.fromisoformat(e["start"]).date() == tomorrow
          and datetime.fromisoformat(e["start"]).hour == 13 for e in ev), f"tools {used}, events {[(e['title'], e['start']) for e in ev]}, answer {r['answer'][:120]!r}")

    r, asked, used = fresh("Save Sam Rivera as a contact with the phone number +1 555 0100.", allow=True)
    digits = lambda x: re.sub(r"\D", "", str(x or ""))  # noqa: E731
    people = [c for c in call("GET", "/api/contacts") if "sam" in c["name"].lower()]
    check("contact saved", any("5550100" in digits(c.get("phone")) for c in people), f"tools {used}, contacts {people}, answer {r['answer'][:160]!r}")
    r, asked, used = fresh("Call Sam Rivera.", allow=False)
    calls = [a["arguments"] for a in asked if a["tool"] == "call_start"]
    check("\"find someone in my contacts and call them\" asks to call the right person",
          any("5550100" in digits(a.get("number")) or "sam" in str(a.get("contact", "")).lower() for a in calls),
          f"tools {used}, call requests {calls}, answer {r['answer'][:120]!r}")

    proj = work / "Project"
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "notes.txt").write_text("Budget: 1200\nDeadline: Friday\n", encoding="utf-8")
    (proj / "notes copy.txt").write_text("Budget: 1200\nDeadline: Friday\n", encoding="utf-8")
    (proj / "plan.txt").write_text("Step one: buy paint\n", encoding="utf-8")
    r, asked, used = fresh("Find duplicate files in my Project folder.", allow=False)
    check("\"organize my project\" finds the duplicates", "files_duplicates" in used and "notes" in r["answer"].lower(),
          f"tools {used}, answer {r['answer'][:160]!r}")
    r, asked, used = fresh("Move the file Project/notes copy.txt into the folder Project/Duplicates.", allow=True)
    check("...and moves the copy with permission", (proj / "Duplicates" / "notes copy.txt").exists()
          and (proj / "notes.txt").exists() and not (proj / "notes copy.txt").exists(),
          f"tools {used}, asked {[a['tool'] for a in asked]}, Project now {sorted(x.relative_to(proj).as_posix() for x in proj.rglob('*'))}, "
          f"answer {r['answer'][:160]!r}")

    r, asked, used = fresh("Watch the file Project/notes.txt and alert me when it changes.", allow=True)
    ws = call("GET", "/api/watches")
    check("\"watch this until it changes\" sets up a real watch", any("notes.txt" in w["target"] for w in ws),
          f"tools {used}, watches {[w['target'] for w in ws]}, answer {r['answer'][:120]!r}")

    r, asked, used = fresh("Make a PowerPoint presentation called solar.pptx with three slides about solar power.", allow=True)
    decks = sorted((x for x in work.rglob("*.pptx") if "solar" in x.name.lower()), key=lambda x: -x.stat().st_mtime)
    slides, text = 0, ""
    if decks:
        from pptx import Presentation
        deck = Presentation(str(decks[0]))
        slides = len(deck.slides)
        text = " ".join(sh.text_frame.text for sl in deck.slides for sh in sl.shapes if sh.has_text_frame).lower()
    check("\"make me a presentation\" makes a real deck", slides >= 3 and "solar" in text,
          f"tools {used}, deck {decks[0].name if decks else None}, {slides} slides, text {text[:100]!r}, answer {r['answer'][:1200]!r}")

    r, asked, used = fresh("Translate this into Spanish and save it: Good morning, my friend. The market opens at six.",
                           allow=True)
    saved = sorted(work.rglob("*Spanish*.txt"), key=lambda x: -x.stat().st_mtime)
    said = saved[0].read_text(encoding="utf-8").lower() if saved else ""
    check("\"translate this\" saves a real translation", "translate_doc" in used + [a["tool"] for a in asked]
          and any(w in said for w in ("buenos", "amigo", "mercado")), f"tools {used}, file {saved[0].name if saved else None}, "
          f"text {said[:160]!r}")

    r, asked, used = fresh("Search the web for the boiling point of water at sea level in degrees Celsius, and give me "
                           "the answer with the link to your source.", allow=True)
    worked = [t["tool"] for t in r["tools"] if t.get("ok")]  # the web must really have answered, not the model's memory
    check("\"research this\" answers from the real web with a source",
          any(t in worked for t in ("web_search", "web_read", "research_report")) and "100" in r["answer"]
          and "http" in r["answer"], f"tools {r['tools']}, answer {r['answer'][:200]!r}")

    # Outside sources with backups, through the real model: the weather and a currency conversion
    r, asked, used = fresh("What's the weather in Paris right now?", allow=True)
    worked = [t["tool"] for t in r["tools"] if t.get("ok")]
    check("weather from a real source", "weather" in worked and re.search(r"-?\d+(\.\d+)?\s*°?C", r["answer"]) is not None,
          f"tools {r['tools']}, answer {r['answer'][:160]!r}")
    r, asked, used = fresh("Convert 100 US dollars to euros at today's rate.", allow=True)
    worked = [t["tool"] for t in r["tools"] if t.get("ok")]
    check("currency at today's real rate", "currency_convert" in worked and re.search(r"\d", r["answer"]) is not None
          and "eur" in r["answer"].lower() + "€", f"tools {r['tools']}, answer {r['answer'][:160]!r}")

    # Atlas Vision: a real picture, looked at by whichever installed local model can see (CI pulls moondream)
    import base64
    import io

    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (640, 360), "white")
    d = ImageDraw.Draw(img)
    d.ellipse((40, 60, 280, 300), fill=(220, 20, 20))
    d.text((330, 120), "STOP", fill="black", font=ImageFont.load_default(size=110))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    pic = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    seen = []
    for question in ("What colour is the circle in this picture?", "What word is written in this picture?"):
        try:
            seen.append(call("POST", "/api/camera/look", {"image": pic, "question": question})["answer"])
        except urllib.error.HTTPError as exc:
            seen.append(f"error {exc.code}: {exc.read().decode()[:200]}")
    check("Atlas Vision reads a real picture (colour and word)", "red" in seen[0].lower() and "stop" in seen[1].lower(),
          f"answers {seen}")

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
