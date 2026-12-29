import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

SNAPSHOT_PARTS = ("data", "snapshots")
FULL_HASH_RE = re.compile(r"[0-9a-fA-F]{40}")
GateResult = tuple[bool, str]


def is_snapshot_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    raw_parts = path.split("/")
    return (
        len(parts) > 2
        and parts[:2] == SNAPSHOT_PARTS
        and ".." not in parts
        and "." not in raw_parts
        and "" not in raw_parts
    )


def incomplete_file_list_reason(pr: dict[str, Any]) -> str | None:
    files = pr.get("files")
    if not isinstance(files, list):
        return "PR file list is missing or invalid; cannot determine whether PR is snapshot-only"
    changed = pr.get("changedFiles")
    if type(changed) is int and len(files) < changed:
        return (
            f"incomplete PR file list ({len(files)} of {changed} changed files); "
            "cannot determine whether PR is snapshot-only"
        )
    return None


def is_snapshot_only_pr(pr: dict[str, Any]) -> bool:
    if incomplete_file_list_reason(pr) is not None:
        return False
    files = pr["files"]
    if not files:
        return False
    paths: list[str] = []
    for entry in files:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            return False
        paths.append(entry["path"])
    previous = pr.get("previousPaths", [])
    if not isinstance(previous, list):
        return False
    for old_path in previous:
        if not isinstance(old_path, str):
            return False
        paths.append(old_path)
    return all(is_snapshot_path(path) for path in paths)


def snapshot_approval_notes(pr: dict[str, Any]) -> list[str]:
    if is_snapshot_only_pr(pr):
        return ["snapshot-only PR requires owner approval"]
    return []


def read_evaluation(path: Path) -> object:
    if path.is_symlink():
        raise ValueError(f"evaluation file must not be a symlink: {path}")
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_eval(pr: dict[str, Any], root: Path, evaluation_path: Path | None = None) -> object:
    if not is_snapshot_only_pr(pr):
        return None
    return read_evaluation(evaluation_path or (root / ".agent-runs" / "evaluation.json"))


def check_evaluation(pr: dict[str, Any], evaluation: object) -> GateResult:
    if reason := incomplete_file_list_reason(pr):
        return False, reason
    if not is_snapshot_only_pr(pr):
        return True, "not a snapshot-only PR"
    if evaluation is None:
        return False, "missing .agent-runs/evaluation.json"
    if not isinstance(evaluation, dict):
        return False, "malformed evaluation.json: expected a JSON object"
    expected_head = pr.get("headRefOid")
    head = evaluation.get("head")
    if not isinstance(head, str) or not FULL_HASH_RE.fullmatch(head):
        return False, f"evaluation.json head must be a 40-character commit hash, got {head!r}"
    if not isinstance(expected_head, str) or head != expected_head:
        return False, f"evaluation.json head is {head}, expected {expected_head}"
    static = evaluation.get("static")
    if static != "pass":
        return False, f"static evaluation on {head} is {static!r}, expected 'pass'"
    return True, f"static evaluation passed on {head}; model run pending Step 3"
