import argparse
import json
import os
import runpy
import shlex
import subprocess  # nosec B404
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
HEADS = "refs/heads/"
Runner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]
append_jsonl: Callable[[Path, dict[str, Any]], None] = runpy.run_path(
    str(HARNESS_DIR / "record-run.py")
)["append_jsonl"]


class MergeError(Exception):
    pass


def positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("PR number must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("PR number must be a positive integer")
    return parsed


def run_command(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)  # nosec B603


def emit_output(result: subprocess.CompletedProcess[str]) -> None:
    for text, stream in ((result.stdout, sys.stdout), (result.stderr, sys.stderr)):
        if text:
            stream.write(text if text.endswith("\n") else f"{text}\n")


def run_checked(
    runner: Runner, args: list[str], cwd: Path, *, show_output: bool = False
) -> subprocess.CompletedProcess[str]:
    try:
        result = runner(args, cwd)
    except OSError as exc:
        raise MergeError(f"{shlex.join(args)} failed: {exc}") from exc
    if show_output:
        emit_output(result)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        suffix = f": {detail}" if detail and not show_output else ""
        raise MergeError(f"{shlex.join(args)} failed (exit {result.returncode}){suffix}")
    return result


def parse_json_object(text: str, source: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise MergeError(f"invalid JSON from {source}: {exc}") from exc
    if not isinstance(data, dict):
        raise MergeError(f"expected JSON object from {source}")
    return data


def read_gh_json(pr: int, fields: str, runner: Runner, cwd: Path) -> dict[str, Any]:
    result = run_checked(runner, ["gh", "pr", "view", str(pr), "--json", fields], cwd)
    return parse_json_object(result.stdout, "gh pr view")


def read_head_info(pr: int, runner: Runner, cwd: Path) -> tuple[str, str]:
    data = read_gh_json(pr, "headRefOid,headRefName", runner, cwd)
    head_oid, head_name = data.get("headRefOid"), data.get("headRefName")
    if not (isinstance(head_oid, str) and head_oid and isinstance(head_name, str) and head_name):
        raise MergeError("missing headRefOid or headRefName in gh pr view output")
    return head_oid, head_name


def read_merge_commit(pr: int, runner: Runner, cwd: Path) -> str:
    commit = read_gh_json(pr, "mergeCommit", runner, cwd).get("mergeCommit")
    oid = commit.get("oid") if isinstance(commit, dict) else None
    if not isinstance(oid, str) or not oid:
        raise MergeError("missing mergeCommit.oid in gh pr view output")
    return oid


def list_worktrees(runner: Runner, cwd: Path) -> dict[str, str]:
    result = run_checked(runner, ["git", "worktree", "list", "--porcelain"], cwd)
    worktrees: dict[str, str] = {}
    for block in result.stdout.strip().split("\n\n"):
        if not block.strip():
            continue
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        if "worktree" in fields:
            worktrees[os.path.realpath(fields["worktree"])] = fields.get("branch", "").removeprefix(
                HEADS
            )
    if not worktrees:
        raise MergeError("git worktree list returned no worktrees")
    return worktrees


def collect_pr_worktrees(
    run_log: Path, pr: int, head_name: str, git_worktrees: dict[str, str]
) -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    if run_log.is_file():
        for raw_line in run_log.read_text(encoding="utf-8").splitlines():
            if not raw_line.strip():
                continue
            entry = parse_json_object(raw_line, str(run_log))
            if type(entry.get("pr")) is not int or entry["pr"] != pr:
                continue
            worktree = entry.get("worktree")
            if not isinstance(worktree, str) or not os.path.isabs(worktree):
                continue
            path = os.path.realpath(worktree)
            created_raw = entry.get("created_on_branch")
            created = created_raw if isinstance(created_raw, str) and created_raw else None
            if path not in found or (found[path] is None and created is not None):
                found[path] = created
    for path, branch in git_worktrees.items():
        if branch == head_name and path not in found:
            found[path] = head_name
    return found


def record_merged(
    root: Path,
    pr: int,
    head_name: str,
    head_oid: str,
    merge_commit: str,
    found: dict[str, str | None],
) -> None:
    run_log = root / ".agent-runs" / "run-log.jsonl"
    base: dict[str, Any] = {
        "event": "merged",
        "pr": pr,
        "branch": head_name,
        "merge_commit": merge_commit,
        "reviewed_commit": head_oid,
    }
    if not found:
        missing = str(root / ".agent-runs" / f"no-worktree-PR-{pr}")
        record = base | {
            "worktree": missing,
            "created_on_branch": head_name,
            "worktree_missing": True,
        }
        append_jsonl(run_log, record)
        return
    for worktree, created in found.items():
        append_jsonl(
            run_log, base | {"worktree": worktree, "created_on_branch": created or head_name}
        )


def merge_pr(pr: int, runner: Runner, cwd: Path) -> None:
    head_oid, head_name = read_head_info(pr, runner, cwd)
    gates = [sys.executable, str(HARNESS_DIR / "check-merge-gates.py"), str(pr)]
    run_checked(runner, gates, cwd, show_output=True)
    merge_cmd = ["gh", "pr", "merge", str(pr), "--squash", "--match-head-commit", head_oid]
    run_checked(runner, merge_cmd, cwd)
    merge_commit = read_merge_commit(pr, runner, cwd)
    worktrees = list_worktrees(runner, cwd)
    root = Path(next(iter(worktrees)))
    found = collect_pr_worktrees(root / ".agent-runs" / "run-log.jsonl", pr, head_name, worktrees)
    record_merged(root, pr, head_name, head_oid, merge_commit, found)
    cleanup = [sys.executable, str(HARNESS_DIR / "cleanup-pr-branches.py"), str(pr)]
    run_checked(runner, cleanup, cwd, show_output=True)
    run_checked(runner, [*cleanup, "--apply"], cwd, show_output=True)


def main(
    argv: list[str] | None = None, runner: Runner = run_command, cwd: Path | None = None
) -> int:
    parser = argparse.ArgumentParser(prog="merge-pr.py")
    parser.add_argument("pr", type=positive_int)
    args = parser.parse_args(argv)
    try:
        merge_pr(args.pr, runner, cwd or Path.cwd())
    except (MergeError, OSError) as exc:
        print(f"merge-pr: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
