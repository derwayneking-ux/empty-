"""No release that scores worse: every capability Atlas lists must name a test that really exists, and the list of
capabilities (and of built ideas) may grow but never quietly shrink."""

from __future__ import annotations

import re
from pathlib import Path

from atlas.capabilities import CAPABILITIES

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
FLOOR_CAPABILITIES = 150  # raise it as Atlas grows; lowering it needs a reason in the commit
FLOOR_IDEAS_BUILT = 180   # ideas "in Atlas" plus "new this session" in docs/jarvis-300-ideas.md


def _functions() -> dict[str, set[str]]:
    out = {}
    for f in TESTS.glob("test_*.py"):
        out[f.name] = set(re.findall(r"^def (test_\w+)\(", f.read_text(encoding="utf-8"), re.M))
    return out


def _robot_steps() -> set[str]:
    return set(re.findall(r'step\("([^"]+)"', (TESTS / "e2e" / "e2e.mjs").read_text(encoding="utf-8")))


def problems_in(ref: str, funcs: dict[str, set[str]], steps: set[str]) -> list[str]:
    bad = []
    for part in [p.strip() for p in re.split(r";|,(?= ?test_)", ref) if p.strip()]:
        if m := re.match(r"(test_\w+\.py)(?:::(test_\w+)(\*)?)?", part):
            file, fn, star = m.groups()
            if file not in funcs:
                bad.append(f"{part}: no file {file}")
            elif fn and not (any(f.startswith(fn) for f in funcs[file]) if star else fn in funcs[file]):
                bad.append(f"{part}: no test {fn} in {file}")
        elif m := re.match(r"test_\w+$", part):
            if not any(part in fs for fs in funcs.values()):
                bad.append(f"{part}: no such test")
        elif part.startswith("robot: "):
            name = part[len("robot: "):]
            short = re.sub(r"\s*\(.*\)$", "", name)  # a note in brackets after the step's name
            if name not in steps and short not in steps:
                bad.append(f"{part}: no robot step {short!r}")
        elif m := re.search(r"(\w+\.py)", part):
            if not (TESTS / m.group(1)).exists():
                bad.append(f"{part}: no script {m.group(1)}")
        elif re.match(r"(real-AI check|build\.yml|Soak|e2e robot|live)\b", part):
            needs = {"real-AI": TESTS / "real_ai_check.py", "build.yml": ROOT / ".github/workflows/build.yml",
                     "Soak": ROOT / ".github/workflows/soak.yml", "e2e robot": TESTS / "e2e/e2e.mjs",
                     "live": TESTS / "sources_check.py"}
            if not any(part.startswith(k) and v.exists() for k, v in needs.items()):
                bad.append(f"{part}: the check it names is missing")
        else:
            bad.append(f"{part}: not a test Atlas can find")
    return bad


def test_every_capability_names_a_test_that_exists():
    funcs, steps = _functions(), _robot_steps()
    bad = []
    for c in CAPABILITIES:
        if c.get("status") != "tested":
            continue
        if not str(c.get("test", "")).strip():
            bad.append(f"{c['name']}: says tested but names no test")
            continue
        bad += [f"{c['name']}: {b}" for b in problems_in(str(c["test"]), funcs, steps)]
    assert bad == [], "\n".join(bad)


def test_nothing_is_quietly_lost():
    assert len(CAPABILITIES) >= FLOOR_CAPABILITIES, f"{len(CAPABILITIES)} capabilities, fewer than {FLOOR_CAPABILITIES}"
    names = [c["name"] for c in CAPABILITIES]
    assert len(names) == len(set(names)), "a capability is listed twice"
    doc = (ROOT / "docs" / "jarvis-300-ideas.md").read_text(encoding="utf-8")
    counts = {k: int(v) for k, v in re.findall(r"^\| (✅ In Atlas, tested|🆕 New this session) \| (\d+) \|$", doc, re.M)}
    assert sum(counts.values()) >= FLOOR_IDEAS_BUILT, counts
    rows = re.findall(r"^\| A?\d+ \| .*? \| (.*?) \| .*? \|$", doc, re.M)
    assert len(rows) == 300 and rows.count("✅ In Atlas, tested") == counts["✅ In Atlas, tested"]


def test_the_checker_catches_a_made_up_test():
    funcs, steps = _functions(), _robot_steps()
    assert problems_in("test_app.py::test_that_does_not_exist", funcs, steps)
    assert problems_in("robot: flying car", funcs, steps)
    assert problems_in("trust me", funcs, steps)
    assert not problems_in("test_app.py::test_changes_need_the_atlas_header; robot: chat", funcs, steps)
