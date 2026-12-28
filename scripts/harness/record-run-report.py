import argparse
import json
import re
import runpy
import subprocess  # nosec B404
import sys
from pathlib import Path

SPEC_CHECK = runpy.run_path(str(Path(__file__).with_name("spec-check.py")))


def plain_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise argparse.ArgumentTypeError("value must hold only letters, digits, _ and -")
    return value


def report_is_fresh(worktree: Path, dispatch_id: str, report_path: Path) -> bool:
    dispatch_path = worktree / ".agent-runs" / "dispatch.json"
    if not dispatch_path.is_file():
        return False
    try:
        meta = json.loads(dispatch_path.read_text(encoding="utf-8"))
    except OSError, json.JSONDecodeError:
        return False
    if not isinstance(meta, dict) or meta.get("dispatch") != dispatch_id:
        return False
    return report_path.stat().st_mtime_ns > dispatch_path.stat().st_mtime_ns


def save_report(worktree: Path, dispatch_id: str) -> str | None:
    report_path = worktree / ".agent-runs" / "report.md"
    saved = worktree / ".agent-runs" / f"report-{dispatch_id}.md"
    if saved.exists() or not report_path.is_file():
        return None
    fresh = report_is_fresh(worktree, dispatch_id, report_path)
    content = report_path.read_bytes()
    try:
        named = set(SPEC_CHECK["named_dispatches"](content.decode("utf-8")))
    except UnicodeDecodeError:
        return f"report is not UTF-8: {report_path}"
    if named - {dispatch_id}:
        return f"report.md names {', '.join(sorted(named))}, not {dispatch_id}"
    if named and fresh:
        saved.write_bytes(content)
    return None


def evaluate_report(
    worktree: Path, dispatch_id: str, spec_check: Path
) -> tuple[int, str | list[str]]:
    refusal = save_report(worktree, dispatch_id)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2, ""
    report_path = worktree / ".agent-runs" / f"report-{dispatch_id}.md"
    if not report_path.is_file():
        return 0, "missing"
    if not spec_check.is_file():
        print(f"spec-check not found: {spec_check}", file=sys.stderr)
        return 1, ""
    proc = subprocess.run(  # nosec B603
        [sys.executable, str(spec_check), str(report_path), "--kind", "report"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return 0, "ok"
    if proc.returncode == 1:
        output = proc.stdout if proc.stdout.strip() else proc.stderr
        missing = [line.strip() for line in output.splitlines() if line.strip()]
        return 0, missing if missing else ["invalid report"]
    print(f"spec-check failed with exit code {proc.returncode}", file=sys.stderr)
    return 1, ""


def marked_dispatch(worktree: Path) -> str | None:
    try:
        text = (worktree / ".agent-runs" / "dispatch.json").read_text(encoding="utf-8")
        return json.loads(text)["dispatch"]
    except OSError, ValueError, KeyError, TypeError:
        return None


def recorded_events(run_log: Path, dispatch_id: str) -> set[str]:
    if not run_log.is_file():
        return set()
    lines = run_log.read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in lines if line.strip()]
    return {
        entry.get("event", "dispatch")
        for entry in entries
        if isinstance(entry, dict) and entry.get("dispatch") == dispatch_id
    }


def dispatch_refusal(worktree: Path, dispatch_id: str, run_log: Path) -> str | None:
    if not worktree.is_dir():
        hint = "start the worker first, then record it with its worktree path"
        return f"worktree does not exist: {worktree}; {hint}"
    try:
        if recorded_events(run_log, dispatch_id):
            return f"dispatch is already in the run log: {dispatch_id}; add a PR with finish --pr"
        previous = marked_dispatch(worktree)
        if previous and not recorded_events(run_log, previous) & {"finish", "stop"}:
            return f"finish or stop the earlier dispatch in this worktree first: {previous}"
    except ValueError as exc:
        return f"invalid run log json: {exc}"
    return None
