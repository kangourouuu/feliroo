import argparse
import json
import os
import runpy
import subprocess  # nosec B404
import sys
from pathlib import Path

SPEC_CHECK = Path(__file__).resolve().parent / "spec-check.py"
REPORT_CHECKS = runpy.run_path(str(Path(__file__).resolve().parent / "record-run-report.py"))
evaluate_report = REPORT_CHECKS["evaluate_report"]
plain_id = REPORT_CHECKS["plain_id"]
STOP = runpy.run_path(str(Path(__file__).resolve().parent / "record-run-stop.py"))
run_log_path = runpy.run_path(str(Path(__file__).with_name("run-log-path.py")))["run_log_path"]


def non_empty(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("value must not be empty")
    return value


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("value must be an integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("value must be greater than zero")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="record-run.py")
    subparsers = parser.add_subparsers(dest="command", required=True)

    dispatch = subparsers.add_parser("dispatch")
    dispatch.add_argument("--run-log", type=non_empty)
    dispatch.add_argument("--pr", type=positive_int, default=None)
    dispatch.add_argument("--dispatch", required=True, type=plain_id)
    dispatch.add_argument("--worktree", required=True, type=non_empty)
    dispatch.add_argument("--branch", required=True, type=non_empty)
    dispatch.add_argument("--agent", required=True, type=non_empty)
    dispatch.add_argument("--model", required=True, type=non_empty)
    dispatch.add_argument("--tier", required=True, type=non_empty)

    finish = subparsers.add_parser("finish")
    finish.add_argument("--run-log", type=non_empty)
    finish.add_argument("--pr", type=positive_int, default=None)
    finish.add_argument("--dispatch", required=True, type=plain_id)
    finish.add_argument("--outcome", required=True, type=non_empty)
    finish.add_argument("--verdict", required=True)
    finish.add_argument("--reviewed-commit", required=True)
    finish.add_argument("--approved", choices=("true", "false"), default=None)

    STOP["add_stop_parser"](subparsers, non_empty, positive_int)
    return parser


def git_branch_state(worktree: Path) -> tuple[str | None, bool]:
    if not (worktree / ".git").exists():
        return None, False
    sym = subprocess.run(  # nosec B603, B607
        ["git", "-C", str(worktree), "symbolic-ref", "--quiet", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if sym.returncode == 0 and sym.stdout.strip():
        return sym.stdout.strip(), False
    head = subprocess.run(  # nosec B603, B607
        ["git", "-C", str(worktree), "rev-parse", "--verify", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if head.returncode == 0:
        return None, True
    return None, False


def append_jsonl(run_log: Path, record: dict) -> None:
    run_log.parent.mkdir(parents=True, exist_ok=True)
    with run_log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def find_dispatch_record(run_log: Path, dispatch_id: str) -> dict | None:
    if not run_log.is_file():
        return None
    matched = None
    for raw_line in run_log.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip():
            continue
        entry = json.loads(raw_line)
        if (
            isinstance(entry, dict)
            and entry.get("dispatch") == dispatch_id
            and entry.get("event", "dispatch") == "dispatch"
            and "worktree" in entry
        ):
            matched = entry
    return matched


def handle_dispatch(args: argparse.Namespace) -> int:
    worktree = Path(os.path.abspath(args.worktree))
    refusal = REPORT_CHECKS["dispatch_refusal"](worktree, args.dispatch, Path(args.run_log))
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 2
    runs_dir = worktree / ".agent-runs"
    runs_dir.mkdir(exist_ok=True)
    dispatch_data = {"dispatch": args.dispatch, "pr": args.pr}
    (runs_dir / "dispatch.json").write_text(json.dumps(dispatch_data) + "\n", encoding="utf-8")

    git_branch, detached = git_branch_state(worktree)
    created_on_branch = None if detached else (git_branch or args.branch)
    record = {
        "event": "dispatch",
        "pr": args.pr,
        "dispatch": args.dispatch,
        "branch": args.branch,
        "agent": args.agent,
        "model": args.model,
        "tier": args.tier,
        "worktree": str(worktree),
        "created_on_branch": created_on_branch,
        "detached": detached,
        "report": "",
    }
    append_jsonl(Path(args.run_log), record)
    return 0


def handle_finish(args: argparse.Namespace, spec_check: Path) -> int:
    run_log = Path(args.run_log)
    try:
        dispatch_entry = find_dispatch_record(run_log, args.dispatch)
    except json.JSONDecodeError as exc:
        print(f"invalid run log json: {exc}", file=sys.stderr)
        return 2
    if dispatch_entry is None:
        print(f"dispatch not found in run log: {args.dispatch}", file=sys.stderr)
        return 2

    worktree = Path(dispatch_entry["worktree"])
    exit_code, report_result = evaluate_report(worktree, args.dispatch, spec_check)
    if exit_code != 0:
        return exit_code

    git_branch, detached = git_branch_state(worktree)
    created_on_branch = dispatch_entry.get("created_on_branch")
    checked_out_branch = None if detached else (git_branch or created_on_branch)
    approved = None if args.approved is None else args.approved == "true"
    pr_number = args.pr if args.pr is not None else dispatch_entry.get("pr")
    record = {
        "event": "finish",
        "pr": pr_number,
        "dispatch": args.dispatch,
        "branch": dispatch_entry["branch"],
        "agent": dispatch_entry["agent"],
        "model": dispatch_entry["model"],
        "tier": dispatch_entry["tier"],
        "worktree": dispatch_entry["worktree"],
        "created_on_branch": created_on_branch,
        "checked_out_branch": checked_out_branch,
        "detached": detached,
        "outcome": args.outcome,
        "verdict": args.verdict,
        "reviewed_commit": args.reviewed_commit,
        "approved": approved,
        "report": report_result,
    }
    append_jsonl(run_log, record)
    return 0


def main(argv: list[str] | None = None, spec_check: Path = SPEC_CHECK) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    try:
        args.run_log = args.run_log or run_log_path()
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.command == "dispatch":
        return handle_dispatch(args)
    if args.command == "stop":
        return STOP["handle_stop"](args, find_dispatch_record, append_jsonl)
    return handle_finish(args, Path(spec_check))


if __name__ == "__main__":
    sys.exit(main())
