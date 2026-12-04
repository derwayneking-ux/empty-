"""Repeat the complete Atlas backend pytest suite and keep per-run evidence.

Example (Windows PowerShell or any supported shell, from the repository root):
    python core/scripts/repeat_suite.py --runs 190

The runner intentionally continues after a failed iteration so intermittent failures
are visible in the final report. It returns a non-zero exit code if any run fails.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SUMMARY = re.compile(
    r"(?:(?P<passed>\d+) passed)?\s*,?\s*"
    r"(?:(?P<failed>\d+) failed)?\s*,?\s*"
    r"(?:(?P<errors>\d+) errors?)?\s*,?\s*"
    r"(?:(?P<skipped>\d+) skipped)?\s*,?\s*"
    r"(?:(?P<xfail>\d+) xfailed)?\s*,?\s*"
    r"(?:(?P<xpass>\d+) xpassed)?\s*,?\s*"
    r"(?:(?P<deselected>\d+) deselected)?\s+in\s+(?P<seconds>[\d.]+)s"
)


def parse_summary(output: str) -> dict[str, int | float] | None:
    """Extract pytest's final count line without mistaking dots/progress for results."""
    for line in reversed(output.splitlines()):
        if " in " not in line or "s" not in line:
            continue
        match = SUMMARY.search(line.strip())
        if not match:
            continue
        groups = match.groupdict()
        return {
            "passed": int(groups["passed"] or 0),
            "failed": int(groups["failed"] or 0),
            "errors": int(groups["errors"] or 0),
            "skipped": int(groups["skipped"] or 0),
            "xfailed": int(groups["xfail"] or 0),
            "xpassed": int(groups["xpass"] or 0),
            "deselected": int(groups["deselected"] or 0),
            "pytest_seconds": float(groups["seconds"]),
        }
    return None


def run_repeated(
    command: list[str], *, runs: int, cwd: Path, artifact_dir: Path,
    timeout_seconds: int = 1200,
) -> dict[str, Any]:
    """Run a command repeatedly, preserve each log, and write a machine-readable report."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    for index in range(1, runs + 1):
        started = time.monotonic()
        state = "passed"
        return_code: int | None = None
        output = ""
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
            output = (completed.stdout or "") + (completed.stderr or "")
            return_code = completed.returncode
            if return_code != 0:
                state = "failed"
        except subprocess.TimeoutExpired as exc:
            state = "timed_out"
            stdout = exc.stdout or ""
            stderr = exc.stderr or ""
            if isinstance(stdout, bytes):
                stdout = stdout.decode("utf-8", errors="replace")
            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", errors="replace")
            output = str(stdout) + str(stderr) + f"\nTimed out after {timeout_seconds} seconds.\n"
        except OSError as exc:
            state = "runner_error"
            output = f"Could not start test command: {exc}\n"

        elapsed = round(time.monotonic() - started, 3)
        log_path = artifact_dir / f"run-{index:03d}.log"
        log_path.write_text(output, encoding="utf-8")
        summary = parse_summary(output)
        result = {
            "run": index,
            "state": state,
            "return_code": return_code,
            "elapsed_seconds": elapsed,
            "summary": summary,
            "log": log_path.name,
        }
        results.append(result)
        status_line = f"[{index:03d}/{runs:03d}] {state.upper()} · {elapsed:.1f}s"
        if summary:
            status_line += (
                f" · {summary['passed']} passed · {summary['failed']} failed"
                f" · {summary['errors']} errors · {summary['skipped']} skipped"
            )
        print(status_line, flush=True)

    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "command": command,
        "working_directory": str(cwd),
        "requested_runs": runs,
        "completed_runs": len(results),
        "passed_runs": sum(item["state"] == "passed" for item in results),
        "failed_runs": sum(item["state"] == "failed" for item in results),
        "timed_out_runs": sum(item["state"] == "timed_out" for item in results),
        "runner_error_runs": sum(item["state"] == "runner_error" for item in results),
        "iterations": results,
    }
    report_path = artifact_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"SOAK RESULT: {report['passed_runs']}/{runs} test runs passed; "
        f"{report['failed_runs']} failed, {report['timed_out_runs']} timed out, "
        f"{report['runner_error_runs']} runner errors. Report: {report_path}",
        flush=True,
    )
    return report


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    core_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Repeat the full Atlas backend pytest suite.")
    parser.add_argument("--runs", type=int, default=190, help="Number of complete suite runs (default: 190).")
    parser.add_argument("--timeout-seconds", type=int, default=1200, help="Timeout for each complete suite run.")
    parser.add_argument(
        "--artifacts", type=Path,
        default=core_root / ".atlas-soak",
        help="Directory for per-run logs and report.json.",
    )
    parser.add_argument(
        "pytest_args", nargs=argparse.REMAINDER,
        help="Optional pytest arguments after -- (for example: -- -k phone).",
    )
    args = parser.parse_args()
    if not 1 <= args.runs <= 190:
        parser.error("--runs must be between 1 and 190.")
    if args.timeout_seconds < 1:
        parser.error("--timeout-seconds must be positive.")
    forwarded = list(args.pytest_args)
    if forwarded and forwarded[0] == "--":
        forwarded.pop(0)
    command = [sys.executable, "-m", "pytest", "-q", "--tb=short", *forwarded]
    report = run_repeated(
        command,
        runs=args.runs,
        cwd=core_root,
        artifact_dir=args.artifacts.resolve(),
        timeout_seconds=args.timeout_seconds,
    )
    return 0 if report["passed_runs"] == args.runs else 1


if __name__ == "__main__":
    raise SystemExit(main())
