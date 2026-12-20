"""Public benchmark samples with a REAL brain (idea A147): the same questions and the same scoring for every brain.

- GSM8K (maths word problems): asked of Atlas itself, the way a user asks, so its calculator counts.
- BFCL "simple" (function calling): asked of the brain directly, with the benchmark's own function definitions.

    python tests/benchmark_check.py [model] [--brain ollama] [--gsm 10] [--bfcl 15]

A cloud brain reads its key from its usual variable (GROQ_API_KEY, ANTHROPIC_API_KEY, ...). Scores go to the
console, to benchmark-results.json and, in GitHub Actions, to the job summary. Small samples: compare brains with
each other, do not quote them as official scores. The check fails only when the run itself breaks.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from atlas import bench, llm  # noqa: E402
from atlas.config import PROVIDERS  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("model", nargs="?", default="")
ap.add_argument("--brain", default="ollama", choices=sorted(PROVIDERS))
ap.add_argument("--gsm", type=int, default=10)
ap.add_argument("--bfcl", type=int, default=15)
opt = ap.parse_args()
model = opt.model or PROVIDERS[opt.brain]["model"]
key = "local" if opt.brain == "ollama" else os.environ.get(PROVIDERS[opt.brain]["env"], "")
if not key:
    sys.exit(f"No key for {opt.brain}: set {PROVIDERS[opt.brain]['env']}.")

SAMPLES = Path(__file__).resolve().parent / "benchmarks"
data = Path(tempfile.mkdtemp(prefix="atlas-bench-"))
URL = ""


def call(method: str, path: str, body: dict | None = None, timeout: float = 900) -> dict:
    req = urllib.request.Request(URL + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", "x-atlas-client": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def gsm() -> list[dict]:
    out = []
    for item in bench.load("gsm8k_sample.jsonl", SAMPLES)[:opt.gsm]:
        call("POST", "/api/chat/reset", {})
        t0 = time.time()
        try:
            r = call("POST", "/api/chat", {"text": bench.GSM_ASK.format(q=item["question"])})
            answer, tools = r["answer"], [t["tool"] for t in r["tools"]]
        except Exception as exc:  # noqa: BLE001 - one question that broke is scored wrong, the run goes on
            answer, tools = f"(error: {exc})", []
        ok = bench.gsm_correct(bench.gsm_reply_number(answer), item["answer"])
        out.append({"id": item["id"], "ok": ok, "gold": item["answer"], "got": bench.last_number(bench.gsm_reply_number(answer)),
                    "tools": tools, "seconds": round(time.time() - t0, 1)})
        print(f"{'PASS' if ok else 'FAIL'} {item['id']}: expected {item['answer']}, got {out[-1]['got']} "
              f"(tools {tools}, {out[-1]['seconds']} s)", flush=True)
    return out


async def bfcl() -> list[dict]:
    out = []
    system = "Answer the user's request by calling the one function that does it, with the right arguments."
    for item in bench.load("bfcl_simple_sample.jsonl", SAMPLES)[:opt.bfcl]:
        specs, names = bench.bfcl_tools(item["functions"])
        t0 = time.time()
        try:
            reply = await llm.complete(opt.brain, key, model, system, [llm.user_message(item["question"])], specs)
            first = reply.tool_calls[0] if reply.tool_calls else None
            name, args = (names.get(first.name, first.name), first.arguments) if first else ("", {})
        except Exception as exc:  # noqa: BLE001
            name, args = "", {"error": str(exc)[:200]}
        ok, why = bench.bfcl_correct(name, args, item["ground_truth"])
        out.append({"id": item["id"], "ok": ok, "why": why, "call": {"name": name, "args": args},
                    "seconds": round(time.time() - t0, 1)})
        print(f"{'PASS' if ok else 'FAIL'} {item['id']}: {why} ({out[-1]['seconds']} s)", flush=True)
    return out


env = {**os.environ, "ATLAS_DATA_DIR": str(data), "ATLAS_WORKSPACE": str(data / "workspace"), "ATLAS_NO_WINDOW": "1",
       "OLLAMA_ENABLED": "1"}
proc = subprocess.Popen([sys.executable, "-m", "atlas"], env=env)
try:
    port_file = data / "port.txt"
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
    if opt.brain != "ollama":
        call("POST", "/api/keys", {"provider": opt.brain, "key": key})
    call("POST", "/api/settings", {"provider": opt.brain, "model": model})
    g = gsm()
    b = asyncio.run(bfcl())
finally:
    proc.terminate()
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()

score = {"brain": opt.brain, "model": model,
         "gsm8k": {"passed": sum(x["ok"] for x in g), "of": len(g), "items": g},
         "bfcl_simple": {"passed": sum(x["ok"] for x in b), "of": len(b), "items": b}}
Path("benchmark-results.json").write_text(json.dumps(score, indent=1), encoding="utf-8")
lines = [f"### Public benchmark samples: {opt.brain} / {model}", "",
         "| Benchmark | Passed | Note |", "|---|---|---|",
         f"| GSM8K (maths word problems, through Atlas) | {score['gsm8k']['passed']} of {len(g)} | answers checked by number |",
         f"| BFCL simple (function calling, the brain directly) | {score['bfcl_simple']['passed']} of {len(b)} | "
         "right function and arguments |", "",
         "Small fixed samples (tests/benchmarks/SOURCES.md): for comparing brains inside Atlas, not official scores."]
print("\n".join(lines))
if os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
if not g or not b:
    sys.exit("The benchmark run did not score anything.")
