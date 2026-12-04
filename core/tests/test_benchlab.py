"""The Benchmark Lab itself: every scenario passes on this code, it catches a real regression, and compare() is right."""

from __future__ import annotations

import json

import pytest

from atlas_core import benchlab
from atlas_core.engine import Engine


@pytest.mark.parametrize("sc", benchlab.SCENARIOS, ids=[s.id for s in benchlab.SCENARIOS])
async def test_scenario_passes(sc):
    r = await benchlab.run_one(sc)
    assert r["ok"], f"{sc.id}: {r['error'] or [c for c in r['checks'] if not c['ok']]}"


def test_every_capability_and_the_spec_tests_are_covered():
    caps = {s.capability for s in benchlab.SCENARIOS}
    assert {"planning", "safety", "recovery", "resume", "memory", "skills", "files", "efficiency"} <= caps
    specs = " ".join(s.spec for s in benchlab.SCENARIOS)
    for t in ("approval before send", "reject webpage injection", "stop task", "resume workflow", "preference across restart",
              "recall task", "2 parallel research", "multi-step task", "file search", "PDF summary", "create document"):
        assert t in specs, t
    assert len({s.id for s in benchlab.SCENARIOS}) == len(benchlab.SCENARIOS)


async def test_the_lab_catches_a_real_regression(monkeypatch):
    """Undo the crash-resume fix and the Lab must flag the resume scenario as a regression."""
    sc = next(s for s in benchlab.SCENARIOS if s.id == "resume.crash_mid_write_not_repeated")
    good = await benchlab.run_one(sc)
    monkeypatch.setattr(Engine, "_begin", lambda self, rid, state, call, risk: None)
    bad = await benchlab.run_one(sc)
    assert good["ok"] and not bad["ok"]
    diff = benchlab.compare({"results": [good]}, {"results": [bad]})
    assert diff["verdict"] == "worse" and diff["regressions"][0]["id"] == sc.id
    assert "not repeated" in diff["regressions"][0]["failed"]


async def test_undoing_recovery_is_caught_too(monkeypatch):
    from atlas_core import recovery

    sc = next(s for s in benchlab.SCENARIOS if s.id == "recovery.give_up_honestly")
    monkeypatch.setattr(recovery, "assess", lambda state: None)
    assert not (await benchlab.run_one(sc))["ok"]


def _r(i, ok, mc=2, tc=1, ms=10):
    return {"id": i, "ok": ok, "checks": [{"check": "c", "ok": ok}], "error": "", "metrics": {"model_calls": mc, "tool_calls": tc, "ms": ms}}


def test_compare_finds_fixes_cost_time_new_and_removed():
    old = {"results": [_r("a", False), _r("b", True, mc=4), _r("c", True, ms=100), _r("gone", True)]}
    new = {"results": [_r("a", True), _r("b", True, mc=6), _r("c", True, ms=1000), _r("fresh", True)]}
    d = benchlab.compare(old, new)
    assert d["verdict"] == "better" and d["fixed"] == [{"id": "a"}]
    assert d["costlier"] == [{"id": "b", "metric": "model_calls", "before": 4, "after": 6}]
    assert d["slower"][0]["id"] == "c" and d["new"] == [{"id": "fresh", "ok": True}] and d["removed"] == [{"id": "gone"}]


def test_small_noise_is_not_a_regression():
    d = benchlab.compare({"results": [_r("a", True, mc=8, ms=10)]}, {"results": [_r("a", True, mc=9, ms=40)]})
    assert d["verdict"] == "same" and not d["costlier"] and not d["slower"]


def test_feature_test_reports_compare_by_check():
    old = {"version": "0.6.3", "results": [{"check": "Stock", "ok": True, "seconds": 3}, {"check": "Flights", "ok": False, "seconds": 9}]}
    new = {"version": "0.6.4", "results": [{"check": "Stock", "ok": False, "why": "no number", "seconds": 30},
                                           {"check": "Flights", "ok": True, "seconds": 8}]}
    d = benchlab.compare_feature_tests(old, new)
    assert d["regressions"] == [{"check": "Stock", "why": "no number"}] and d["fixed"] == [{"check": "Flights"}]
    assert d["slower"][0]["check"] == "Stock" and d["verdict"] == "worse"


def test_main_saves_compares_with_the_last_run_and_fails_on_regression(tmp_path, monkeypatch):
    first = {"suite": "benchlab", "version": "x", "brain": "b", "started": 0, "seconds": 0, "scenarios": 1, "passed": 1, "failed": 0,
             "checks": 1, "checks_passed": 1, "by_capability": {}, "results": [_r("safety.cancel", True)]}
    (tmp_path / "bench-20000101-000000.json").write_text(json.dumps(first))
    code = benchlab.main(["--only", "safety.cancel"], out_dir=tmp_path)
    saved = sorted(tmp_path.glob("bench-*.json"))[-1]
    rep = json.loads(saved.read_text())
    assert code == 0 and rep["diff"]["verdict"] == "same" and saved.with_suffix(".md").exists()

    async def broken(c):
        c.check("broken on purpose", False)

    monkeypatch.setattr(next(s for s in benchlab.SCENARIOS if s.id == "safety.cancel"), "fn", broken)
    assert benchlab.main(["--only", "safety.cancel"], out_dir=tmp_path) == 1
    rep = json.loads(sorted(tmp_path.glob("bench-*.json"))[-1].read_text())
    assert rep["diff"]["regressions"][0]["id"] == "safety.cancel"


def test_markdown_labels_the_brain_as_simulated():
    rep = {"version": "v", "brain": "simulated (scripted)", "passed": 1, "scenarios": 1, "checks_passed": 1, "checks": 1, "seconds": 1,
           "by_capability": {"x": {"passed": 1, "failed": 0}}, "results": [{**_r("a", True), "metrics": {"model_calls": 1, "tool_calls": 0,
                                                                                                    "approvals": 0, "recoveries": 0, "ms": 1}}]}
    assert "simulated" in benchlab.markdown(rep)
