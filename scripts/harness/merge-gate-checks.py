import json
import runpy
import shlex
import subprocess  # nosec B404
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
REPO, MERGE_GATES = "kangourouuu/feliroo", "merge-gates"
Runner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]
SleepFn = Callable[[float], None]
review_checks = runpy.run_path(str(HARNESS_DIR / "review-checks.py"))
check_run_id: Callable[[dict[str, Any]], int | None] = review_checks["check_run_id"]
latest_checks: Callable[[list[dict[str, Any]]], list[dict[str, Any]]] = review_checks[
    "latest_checks"
]


class MergeError(Exception):
    pass


def run_command(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)  # nosec B603


def emit_output(result: subprocess.CompletedProcess[str]) -> None:
    for text, stream in ((result.stdout, sys.stdout), (result.stderr, sys.stderr)):
        if text:
            stream.write(text if text.endswith("\n") else f"{text}\n")


def run_checked(
    runner: Runner, args: list[str], cwd: Path, *, show_output: bool = False, check: bool = True
) -> subprocess.CompletedProcess[str]:
    try:
        result = runner(args, cwd)
    except OSError as exc:
        raise MergeError(f"{shlex.join(args)} failed: {exc}") from exc
    if show_output:
        emit_output(result)
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        suffix = f": {detail}" if detail and not show_output else ""
        raise MergeError(f"{shlex.join(args)} failed (exit {result.returncode}){suffix}")
    return result


def read_pr_checks(pr: int, runner: Runner, cwd: Path) -> list[dict[str, Any]]:
    args = ["gh", "pr", "checks", str(pr), "--json", "name,bucket,state,link"]
    result = run_checked(runner, args, cwd, check=False)
    if result.returncode != 0 and "no checks reported" in result.stderr:
        return []
    if result.returncode != 0 and not result.stdout.strip():
        detail = (result.stderr or result.stdout).strip()
        raise MergeError(f"{shlex.join(args)} failed (exit {result.returncode}): {detail}")
    try:
        data = json.loads(result.stdout)
    except ValueError as exc:
        raise MergeError(f"invalid JSON from gh pr checks: {exc}") from exc
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise MergeError("expected JSON array of objects from gh pr checks")
    return data


def rerun_failed_runs(
    failed: list[dict[str, Any]], reran_ids: set[int], runner: Runner, cwd: Path
) -> None:
    for entry in failed:
        run_id = check_run_id(entry)
        if run_id is None:
            raise MergeError(f"failed {MERGE_GATES} run has no numeric link: {entry.get('link')!r}")
        if run_id in reran_ids:
            state = entry.get("state") or entry.get("bucket")
            raise MergeError(f"{MERGE_GATES} run {run_id} failed after rerun (state={state})")
        run_checked(runner, ["gh", "run", "rerun", str(run_id), "--repo", REPO, "--failed"], cwd)
        reran_ids.add(run_id)


def wait_for_merge_gates(
    pr: int,
    runner: Runner,
    cwd: Path,
    *,
    sleep: SleepFn = time.sleep,
    attempt_limit: int = 30,
    poll_interval: float = 10.0,
) -> list[dict[str, Any]]:
    if attempt_limit <= 0:
        raise MergeError("attempt limit must be positive")
    reran_ids: set[int] = set()
    for attempt in range(1, attempt_limit + 1):
        entries = [c for c in read_pr_checks(pr, runner, cwd) if c.get("name") == MERGE_GATES]
        if not entries:
            raise MergeError(f"no {MERGE_GATES} check entry reported for PR #{pr}")
        current = latest_checks(entries)
        bad = [c for c in current if c.get("bucket") not in ("pass", "pending", "fail", "cancel")]
        if bad:
            raise MergeError(f"{MERGE_GATES} has unexpected status: {bad}")
        failed = [c for c in current if c.get("bucket") in ("fail", "cancel")]
        if not failed and not any(c.get("bucket") == "pending" for c in current):
            return current
        if failed:
            rerun_failed_runs(failed, reran_ids, runner, cwd)
        if attempt == attempt_limit:
            runs = ", ".join(str(check_run_id(c) or "unknown") for c in current)
            why = "after rerun" if reran_ids else "while pending"
            raise MergeError(f"attempt limit ({attempt_limit}) for {MERGE_GATES} {why}: {runs}")
        sleep(poll_interval)
    raise MergeError(f"attempt limit ({attempt_limit}) reached for {MERGE_GATES}")


def update_local_develop(runner: Runner, cwd: Path) -> None:
    cmd = ["git", "symbolic-ref", "--quiet", "--short", "HEAD"]
    head = run_checked(runner, cmd, cwd, check=False)
    branch = head.stdout.strip() if head.returncode == 0 else ""
    if branch != "develop":
        where = f"branch {branch!r}" if branch else (head.stderr.strip() or "detached HEAD")
        raise MergeError(f"expected local 'develop' checked out in {cwd}, found {where}")
    run_checked(runner, ["git", "fetch", "origin", "--prune"], cwd)
    run_checked(runner, ["git", "merge", "--ff-only", "origin/develop"], cwd)


def run_initial_gates(runner: Runner, gates: list[str], cwd: Path) -> None:
    result = run_checked(runner, gates, cwd, show_output=True, check=False)
    if result.returncode == 0:
        return
    fails = [line for line in result.stdout.splitlines() if line.startswith("FAIL ")]
    pr_arg = gates[-1] if gates else ""
    if not (len(fails) == 1 and fails[0].startswith("FAIL 5. checks:") and pr_arg.isdigit()):
        raise MergeError(f"{shlex.join(gates)} failed (exit {result.returncode})")
    checks = latest_checks(read_pr_checks(int(pr_arg), runner, cwd))
    bad = [c for c in checks if c.get("bucket") not in ("pass", "skipping")]
    if not bad or any(c.get("name") != MERGE_GATES for c in bad):
        names = ", ".join(str(c.get("name") or "unknown") for c in bad) or "none"
        raise MergeError(f"{shlex.join(gates)} failed with non-green checks: {names}")
