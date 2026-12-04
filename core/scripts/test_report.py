"""One command that runs every Atlas test this machine can run, reruns failures, and writes an honest report.

    python core/scripts/test_report.py                 # from the repository root (Linux, macOS or Windows)
    python core/scripts/test_report.py --reruns 3      # rerun failing tests up to 3 times (default 2)
    python core/scripts/test_report.py --out report    # where TEST_REPORT.md / .json go (default: ./test-report)

What it runs:
1. the core test suite (pytest). On Linux, if Xvfb and D-Bus are installed, under `xvfb-run dbus-run-session`, so the
   real-desktop tests run instead of skipping. Set ATLAS_KOKORO_DIR to run the real local-voice test too.
2. the Benchmark Lab (atlas_core.benchlab), compared with the previous saved run in the output folder.
3. the desktop unit tests (vitest), if node_modules is installed in desktop/.

Reruns: after the first run, only the tests that failed are run again (pytest --lf), up to --reruns times. A test
that failed and then passed is reported as FLAKY, never as a clean pass, and the first-run numbers are kept.
Skipped tests are listed with their reasons: a skip is not a pass.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "core"
DESKTOP = ROOT / "desktop"


def _arg(name: str, default: str) -> str:
    a = sys.argv[1:]
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default


def _sh(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 3600) -> tuple[int, str, float]:
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        return p.returncode, p.stdout + p.stderr, time.time() - t0
    except FileNotFoundError as exc:
        return 127, str(exc), time.time() - t0
    except subprocess.TimeoutExpired as exc:
        return 124, f"timed out after {timeout} s\n{exc.stdout or ''}", time.time() - t0


def _counts(text: str) -> dict[str, int]:
    out = {}
    # pytest's summary line, e.g. "568 passed, 15 skipped in 128.67s"; other output (D-Bus noise) can follow it
    summary = [ln for ln in text.splitlines() if re.search(r"\d+ (passed|failed|error|errors)\b.* in [\d.]+s", ln)]
    tail = summary[-1] if summary else ""
    for n, k in re.findall(r"(\d+) (passed|failed|skipped|error|errors|xfailed|xpassed|deselected)", tail):
        out["errors" if k.startswith("error") else k] = int(n)
    return out


def pytest_wrapper() -> tuple[list[str], str]:
    if platform.system() == "Linux" and not os.environ.get("DISPLAY") and shutil.which("xvfb-run") and shutil.which("dbus-run-session"):
        return ["xvfb-run", "-a", "dbus-run-session", "--"], "Linux, under a virtual X display and D-Bus session"
    return [], platform.system()


def run_pytest(reruns: int, report_dir: Path) -> dict:
    wrap, where = pytest_wrapper()
    cache = report_dir / ".pytest-cache"
    base = [*wrap, sys.executable, "-m", "pytest", "-q", "-rsfE", "-o", f"cache_dir={cache}"]
    code, out, secs = _sh([*base, "--cache-clear"], CORE)
    first = _counts(out)
    failed_first = sorted(set(re.findall(r"^(?:FAILED|ERROR) (\S+)", out, re.M)))
    skips = sorted(set(re.findall(r"^SKIPPED \[\d+\] (.+)$", out, re.M)))
    rounds = []
    still = failed_first
    for i in range(reruns):
        if not still:
            break
        c2, o2, s2 = _sh([*base, "--lf"], CORE)
        now = sorted(set(re.findall(r"^(?:FAILED|ERROR) (\S+)", o2, re.M)))
        rounds.append({"round": i + 1, "ran": len(still), "still_failing": now, "seconds": round(s2, 1)})
        still = now
    flaky = sorted(set(failed_first) - set(still))
    (report_dir / "pytest-first-run.txt").write_text(out, encoding="utf-8")
    return {"where": where, "first_run": first, "seconds": round(secs, 1), "failed_first": failed_first, "reruns": rounds,
            "flaky": flaky, "still_failing": still, "skipped": skips, "exit": code}


def run_bench(report_dir: Path) -> dict:
    bdir = report_dir / "benchmarks"
    code, out, secs = _sh([sys.executable, "-c", "import sys; from pathlib import Path; from atlas_core.benchlab import main; "
                           f"sys.exit(main([], out_dir=Path(r'{bdir}')))"], CORE)
    latest = sorted(bdir.glob("bench-*.json"))
    rep = json.loads(latest[-1].read_text(encoding="utf-8")) if latest else {}
    return {"exit": code, "seconds": round(secs, 1), "scenarios": rep.get("scenarios"), "passed": rep.get("passed"),
            "checks": rep.get("checks"), "checks_passed": rep.get("checks_passed"), "diff": rep.get("diff"),
            "failed": [r["id"] for r in rep.get("results", []) if not r["ok"]], "error": "" if rep else out[-2000:]}


def run_vitest() -> dict:
    if not (DESKTOP / "node_modules").is_dir():
        return {"skipped": "desktop/node_modules is not installed (run npm ci in desktop/)"}
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        return {"skipped": "Node.js is not installed"}
    code, out, secs = _sh([npx, "vitest", "run"], DESKTOP)
    m = re.search(r"Tests\s+(?:(\d+) failed \| )?(\d+) passed", out)
    return {"exit": code, "seconds": round(secs, 1), "passed": int(m.group(2)) if m else None,
            "failed": int(m.group(1)) if m and m.group(1) else (0 if code == 0 else None)}


def markdown(rep: dict) -> str:
    p, b, v = rep["pytest"], rep["benchlab"], rep["vitest"]
    f = p["first_run"]
    lines = [f"# Atlas test report, {rep['when']}", "", f"Machine: {rep['machine']}. Python {rep['python']}. Commit {rep['commit']}.", "",
             "## Core tests (pytest)", "",
             f"First run ({p['where']}): **{f.get('passed', 0)} passed, {f.get('failed', 0)} failed, {f.get('errors', 0)} errors, "
             f"{f.get('skipped', 0)} skipped** in {p['seconds']} s."]
    for r in p["reruns"]:
        lines.append(f"- Rerun {r['round']}: {r['ran']} failing tests run again, {len(r['still_failing'])} still failing.")
    if p["flaky"]:
        lines.append(f"- **Flaky** (failed, then passed on a rerun; not counted as clean): {', '.join(p['flaky'])}")
    if p["still_failing"]:
        lines.append(f"- **Still failing after reruns**: {', '.join(p['still_failing'])}")
    if p["skipped"]:
        lines += ["", "Skipped (not run here, so not proven here):"] + [f"- {s}" for s in p["skipped"]]
    lines += ["", "## Benchmark Lab (real engine, simulated brain)", ""]
    if b.get("scenarios") is not None:
        lines.append(f"**{b['passed']} of {b['scenarios']} scenarios passed** ({b['checks_passed']} of {b['checks']} checks).")
        if b["failed"]:
            lines.append(f"Failed: {', '.join(b['failed'])}")
        if b.get("diff"):
            d = b["diff"]
            lines.append(f"Against the previous run: **{d['verdict']}**" + (f"; regressions: {d['regressions']}" if d["regressions"] else ""))
    else:
        lines.append("The Lab did not run: " + b.get("error", "")[:500])
    lines += ["", "## Desktop unit tests (vitest)", ""]
    lines.append(v.get("skipped") or f"{v.get('passed')} passed, {v.get('failed')} failed in {v.get('seconds')} s.")
    return "\n".join(lines) + "\n"


def main() -> int:
    out = Path(_arg("--out", "test-report")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    reruns = int(_arg("--reruns", "2"))
    _, commit, _ = _sh(["git", "rev-parse", "--short", "HEAD"], ROOT)
    rep = {"when": time.strftime("%Y-%m-%d %H:%M %Z"), "machine": f"{platform.system()} {platform.release()} ({platform.machine()})",
           "python": platform.python_version(), "commit": commit.strip() or "unknown"}
    print("Running the core tests...", flush=True)
    rep["pytest"] = run_pytest(reruns, out)
    print("Running the Benchmark Lab...", flush=True)
    rep["benchlab"] = run_bench(out)
    print("Running the desktop unit tests...", flush=True)
    rep["vitest"] = run_vitest()
    (out / "TEST_REPORT.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = markdown(rep)
    (out / "TEST_REPORT.md").write_text(md, encoding="utf-8")
    print(md)
    bad = rep["pytest"]["still_failing"] or (rep["benchlab"].get("failed") or []) or (rep["vitest"].get("failed") or 0)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
