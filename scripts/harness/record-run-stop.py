import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

COPIED_FIELDS = ("branch", "agent", "model", "tier", "worktree")


def add_stop_parser(
    subparsers: argparse._SubParsersAction,
    non_empty: Callable[[str], str],
    positive_int: Callable[[str], int],
) -> None:
    stop = subparsers.add_parser("stop")
    stop.add_argument("--run-log", type=non_empty)
    stop.add_argument("--pr", type=positive_int, default=None)
    stop.add_argument("--dispatch", required=True, type=non_empty)
    stop.add_argument("--reason", required=True, type=non_empty)


def handle_stop(
    args: argparse.Namespace,
    find_dispatch_record: Callable[[Path, str], dict | None],
    append_jsonl: Callable[[Path, dict], None],
) -> int:
    run_log = Path(args.run_log)
    try:
        dispatch_entry = find_dispatch_record(run_log, args.dispatch)
    except json.JSONDecodeError as exc:
        print(f"invalid run log json: {exc}", file=sys.stderr)
        return 2
    if dispatch_entry is None:
        print(f"dispatch not found in run log: {args.dispatch}", file=sys.stderr)
        return 2
    record = {
        "event": "stop",
        "pr": args.pr if args.pr is not None else dispatch_entry.get("pr"),
        "dispatch": args.dispatch,
        **{field: dispatch_entry[field] for field in COPIED_FIELDS},
        "created_on_branch": dispatch_entry.get("created_on_branch"),
        "reason": args.reason,
        "report": "stopped",
    }
    append_jsonl(run_log, record)
    return 0
