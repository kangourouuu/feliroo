import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

PROTECTED_BRANCHES = {"main", "develop"}
HEADS = "refs/heads/"
PULL_FIELDS = "headRefName,headRefOid,mergeCommit,isCrossRepository"
Runner = Callable[[list[str], Path], bytes]


class StopCleanup(Exception):
    pass


def require(condition: object, message: str) -> None:
    if not condition:
        raise StopCleanup(message)


def parse_json(text: str | bytes, source: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as exc:
        raise StopCleanup(f"unexpected shape in {source}: {exc}") from exc


def is_text(value: object) -> bool:
    return isinstance(value, str) and value != ""


def is_absolute(value: object) -> bool:
    return isinstance(value, str) and os.path.isabs(value)


def is_protected(branch: str) -> bool:
    return branch.casefold() in PROTECTED_BRANCHES


def read_pull_request(pr: int, external: Runner, root: Path) -> tuple[str, str, str]:
    pull = parse_json(
        external(["gh", "pr", "view", str(pr), "--json", PULL_FIELDS], root), "gh pr view"
    )
    shape = "unexpected shape in gh pr view"
    require(
        isinstance(pull, dict)
        and is_text(pull.get("headRefName"))
        and is_text(pull.get("headRefOid")),
        shape,
    )
    require("mergeCommit" in pull and isinstance(pull.get("isCrossRepository"), bool), shape)
    require(pull["mergeCommit"] is not None, f"PR {pr} is not merged")
    require(
        isinstance(pull["mergeCommit"], dict) and is_text(pull["mergeCommit"].get("oid")), shape
    )
    require(not pull["isCrossRepository"], f"PR {pr} comes from another repository")
    require(
        not is_protected(pull["headRefName"]), f"head branch is protected: {pull['headRefName']}"
    )
    return pull["headRefName"], pull["headRefOid"], pull["mergeCommit"]["oid"]


def load_entries(run_log: Path) -> list[dict]:
    require(run_log.is_file(), f"run log not found: {run_log}")
    shape = f"unexpected shape in {run_log}"
    lines = run_log.read_text(encoding="utf-8").splitlines()
    entries = [parse_json(line, str(run_log)) for line in lines if line.strip()]
    for entry in entries:
        require(isinstance(entry, dict) and "pr" in entry, shape)
        require(entry["pr"] is None or type(entry["pr"]) is int, shape)
    return entries


def dispatch_groups(entries: list[dict]) -> list[list[dict]]:
    groups: dict[str, list[dict]] = {}
    for entry in entries:
        if is_text(entry.get("dispatch")):
            groups.setdefault(entry["dispatch"], []).append(entry)
    return list(groups.values())


def worktree_key(entry: dict) -> str | None:
    return os.path.realpath(entry["worktree"]) if is_absolute(entry.get("worktree")) else None


def is_busy(lines: list[dict], pr: int) -> bool:
    running = all(line.get("event", "dispatch") == "dispatch" for line in lines)
    other_pr = any(line["pr"] not in (None, pr) for line in lines)
    return running or other_pr


def busy_worktrees(entries: list[dict], pr: int) -> set[str]:
    return {
        key
        for lines in dispatch_groups(entries)
        if is_busy(lines, pr)
        for key in (worktree_key(line) for line in lines)
        if key
    }


def finished_rule_run(lines: list[dict], pr: int) -> bool:
    return (
        all(line["pr"] is None for line in lines)
        and lines[-1].get("event") in {"finish", "stop"}
        and lines[-1].get("branch") == f"chore/rules-from-pr-{pr}"
    )


def rule_runs(entries: list[dict], pr: int) -> list[dict]:
    busy = busy_worktrees(entries, pr)
    return [
        lines[-1]
        for lines in dispatch_groups(entries)
        if finished_rule_run(lines, pr) and worktree_key(lines[-1]) not in busy
    ]


def rule_run_branches(entries: list[dict], pr: int) -> set[str]:
    branches: set[str] = set()
    for entry in rule_runs(entries, pr):
        for branch in (entry.get("created_on_branch"), entry.get("checked_out_branch")):
            if isinstance(branch, str) and branch:
                branches.add(branch)
    return branches


def read_run_log(run_log: Path, pr: int) -> tuple[set[str], set[str]]:
    entries = load_entries(run_log)
    shape = f"unexpected shape in {run_log}"
    paths, branches = set(), set()
    for entry in [entry for entry in entries if entry["pr"] == pr] + rule_runs(entries, pr):
        require(is_absolute(entry.get("worktree")) and "created_on_branch" in entry, shape)
        require(entry["created_on_branch"] is None or is_text(entry["created_on_branch"]), shape)
        paths.add(os.path.realpath(entry["worktree"]))
        branches.add(entry["created_on_branch"] or "")
        if entry["pr"] is None:
            checked_out = entry.get("checked_out_branch")
            require(checked_out is None or is_text(checked_out), shape)
            if checked_out:
                branches.add(checked_out)
    return paths, branches


def list_orca_worktrees(external: Runner, root: Path) -> dict[str, str]:
    command = ["orca", "worktree", "list", "--repo", f"path:{root}", "--json"]
    data = parse_json(external(command, root), "orca worktree list")
    shape = "unexpected shape in orca worktree list"
    require(
        isinstance(data, dict) and data.get("ok") is True and isinstance(data.get("result"), dict),
        shape,
    )
    rows = data["result"].get("worktrees")
    require(isinstance(rows, list) and data["result"].get("truncated") is False, shape)
    for row in rows:
        require(
            isinstance(row, dict)
            and is_absolute(row.get("path"))
            and isinstance(row.get("branch"), str),
            shape,
        )
        require(row["branch"] == "" or row["branch"].startswith(HEADS), shape)
    worktrees = {os.path.realpath(row["path"]): row["branch"].removeprefix(HEADS) for row in rows}
    require(str(root) in worktrees, shape)
    return worktrees
