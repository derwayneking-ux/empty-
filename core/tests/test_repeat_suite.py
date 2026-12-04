from __future__ import annotations

import json
import sys
from pathlib import Path

from scripts.repeat_suite import parse_summary, run_repeated


def test_parse_pytest_summary_with_passes_skips_and_failures():
    result = parse_summary("15 passed, 2 failed, 1 error, 4 skipped, 1 xfailed, 2 xpassed in 3.21s")
    assert result == {
        "passed": 15, "failed": 2, "errors": 1, "skipped": 4,
        "xfailed": 1, "xpassed": 2, "deselected": 0, "pytest_seconds": 3.21,
    }


def test_parse_pytest_summary_with_deselected_tests():
    result = parse_summary("191 passed, 588 deselected in 0.67s")
    assert result["passed"] == 191 and result["deselected"] == 588


def test_repeat_runner_keeps_each_log_and_machine_report(tmp_path: Path):
    out = tmp_path / "soak"
    cmd = [sys.executable, "-c", "print('2 passed in 0.01s')"]
    report = run_repeated(cmd, runs=2, cwd=tmp_path, artifact_dir=out, timeout_seconds=5)
    assert report["passed_runs"] == 2 and report["completed_runs"] == 2
    assert (out / "run-001.log").read_text(encoding="utf-8").strip() == "2 passed in 0.01s"
    saved = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert saved["requested_runs"] == 2 and len(saved["iterations"]) == 2


def test_repeat_runner_continues_after_failed_iteration(tmp_path: Path):
    cmd = [sys.executable, "-c", "import sys; sys.exit(2)"]
    report = run_repeated(cmd, runs=3, cwd=tmp_path, artifact_dir=tmp_path / "failed", timeout_seconds=5)
    assert report["failed_runs"] == 3 and report["completed_runs"] == 3
