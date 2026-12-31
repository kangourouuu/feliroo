import argparse
import json
import re
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

BRANCH = "chore/snapshots-version-day"
REMOTE_REF = f"refs/heads/{BRANCH}"
LIMIT = 1000
PR_FIELDS = "number,state,headRefOid"
PR_LIST_COMMAND = [
    "pr",
    "list",
    "--head",
    BRANCH,
    "--state",
    "all",
    "--limit",
    str(LIMIT),
    "--json",
    PR_FIELDS,
]
PR_STATES = frozenset({"OPEN", "CLOSED", "MERGED"})
OID_RE = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")

Gh = Callable[[list[str]], str]
GitRunner = Callable[[Path, list[str]], str]


class BranchStateError(Exception):
    pass


@dataclass(frozen=True)
class BranchState:
    action: str
    remote_tip: str | None
    matching_pr: int | None


def run_git(repo: Path, args: list[str]) -> str:
    done = subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=repo, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise BranchStateError(done.stderr.strip() or f"git {args[0]} failed")
    return done.stdout


def run_gh(args: list[str], cwd: Path | None = None) -> str:
    done = subprocess.run(  # nosec B603, B607
        ["gh", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise BranchStateError(done.stderr.strip() or f"gh {' '.join(args[:2])} failed")
    return done.stdout


def read_remote_tip(repo: Path, git_runner: GitRunner = run_git) -> str | None:
    output = git_runner(repo, ["ls-remote", "origin", REMOTE_REF])
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines:
        return None
    if len(lines) != 1:
        raise BranchStateError("unexpected multiple refs from git ls-remote")
    oid, sep, ref = lines[0].partition("\t")
    normalized = oid.lower()
    if sep != "\t" or ref != REMOTE_REF or not OID_RE.fullmatch(normalized):
        raise BranchStateError(f"malformed ls-remote line: {lines[0]}")
    return normalized


def _is_valid_pr(item: Any) -> bool:
    if type(item) is not dict:
        return False
    oid = item.get("headRefOid")
    return (
        type(item.get("number")) is int
        and item.get("state") in PR_STATES
        and type(oid) is str
        and bool(OID_RE.fullmatch(oid.lower()))
    )


def list_pull_requests(gh: Gh) -> list[dict[str, Any]]:
    try:
        items = json.loads(gh(PR_LIST_COMMAND))
    except ValueError as error:
        raise BranchStateError(f"pull request list is not JSON: {error}") from error
    if type(items) is not list or not all(_is_valid_pr(item) for item in items):
        raise BranchStateError("pull request list has malformed entries")
    if len(items) >= LIMIT:
        raise BranchStateError(f"pull request list reached {LIMIT} items and may be truncated")
    return items


def decide_branch_state(
    remote_tip: str | None, pull_requests: Sequence[Mapping[str, Any]]
) -> BranchState:
    open_prs = [pr for pr in pull_requests if pr["state"] == "OPEN"]
    if open_prs:
        numbers = ", ".join(f"#{pr['number']}" for pr in open_prs)
        raise BranchStateError(f"open pull request {numbers} already uses {BRANCH}")
    if remote_tip is None:
        return BranchState(action="new_cycle", remote_tip=None, matching_pr=None)
    matches = [pr for pr in pull_requests if pr["headRefOid"].lower() == remote_tip]
    if matches:
        return BranchState(
            action="delete_leftover",
            remote_tip=remote_tip,
            matching_pr=int(matches[-1]["number"]),
        )
    return BranchState(action="resume", remote_tip=remote_tip, matching_pr=None)


def inspect_branch_state(
    repo: Path, gh: Gh | None = None, git_runner: GitRunner = run_git
) -> BranchState:
    gh_fn: Gh = gh if gh is not None else (lambda args: run_gh(args, cwd=repo))
    remote_tip = read_remote_tip(repo, git_runner=git_runner)
    pull_requests = list_pull_requests(gh_fn)
    return decide_branch_state(remote_tip, pull_requests)


def delete_leftover_branch(repo: Path, git_runner: GitRunner = run_git) -> None:
    if read_remote_tip(repo, git_runner=git_runner) is not None:
        git_runner(repo, ["push", "origin", "--delete", BRANCH])
    local = git_runner(repo, ["branch", "--list", BRANCH]).strip()
    if local:
        git_runner(repo, ["branch", "-D", BRANCH])


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inspect snapshot publish branch state.")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--delete-leftover", action="store_true")
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    gh: Gh | None = None,
    git_runner: GitRunner = run_git,
) -> int:
    args = parse_args(argv)
    try:
        state = inspect_branch_state(args.repo, gh=gh, git_runner=git_runner)
        if args.delete_leftover and state.action == "delete_leftover":
            delete_leftover_branch(args.repo, git_runner=git_runner)
    except BranchStateError as error:
        print(f"refresh-branch-state: {error}", file=sys.stderr)
        return 1
    print(json.dumps(asdict(state)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
