import argparse
import json
import re
import runpy
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

_SB = runpy.run_path(str(Path(__file__).with_name("snapshot-branch.py")))
BRANCH_PREFIX, resolve_branch = _SB["BRANCH_PREFIX"], _SB["resolve_branch"]
REMOTE_REF_PREFIX, LIMIT = f"refs/heads/{BRANCH_PREFIX}", 1000
PR_FIELDS = "number,state,headRefOid,headRefName"
PR_LIST_COMMAND = [
    "pr",
    "list",
    "--search",
    f"head:{BRANCH_PREFIX}",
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
    branch: str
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


def read_remote_tips(repo: Path, git_runner: GitRunner = run_git) -> dict[str, str]:
    cmd, tips = ["ls-remote", "--heads", "origin", f"{REMOTE_REF_PREFIX}*"], {}
    for line in (x for x in git_runner(repo, cmd).splitlines() if x.strip()):
        oid, sep, ref = line.partition("\t")
        norm = oid.lower()
        if sep != "\t" or not ref.startswith(REMOTE_REF_PREFIX) or not OID_RE.fullmatch(norm):
            raise BranchStateError(f"malformed ls-remote line: {line}")
        if (branch := ref.removeprefix("refs/heads/")) in tips:
            raise BranchStateError(f"duplicate ref from git ls-remote: {ref}")
        if _SB["is_valid_branch_name"](branch):
            tips[branch] = norm
    return tips


def _is_valid_pr(item: Any) -> bool:
    if type(item) is not dict:
        return False
    oid, head = item.get("headRefOid"), item.get("headRefName")
    oid_ok = type(oid) is str and bool(OID_RE.fullmatch(oid.lower()))
    ok_num = type(item.get("number")) is int and item.get("state") in PR_STATES
    return ok_num and oid_ok and type(head) is str and bool(head)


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
    remote_tips: Mapping[str, str],
    pull_requests: Sequence[Mapping[str, Any]],
    *,
    run_date: date | str | None = None,
) -> BranchState:
    target = resolve_branch(run_date=run_date, error_cls=BranchStateError)
    prs = [pr for pr in pull_requests if _SB["is_valid_branch_name"](pr["headRefName"])]
    if open_prs := [pr for pr in prs if pr["state"] == "OPEN"]:
        details = ", ".join(f"#{pr['number']} ({pr['headRefName']})" for pr in open_prs)
        raise BranchStateError(f"open pull request {details} already uses a snapshot branch")
    first_lo: BranchState | None = None
    for br, tip in sorted(remote_tips.items(), reverse=True):
        m = [p for p in prs if p["headRefName"] == br and p["headRefOid"].lower() == tip]
        if not m:
            return BranchState("resume", br, tip, None)
        first_lo = first_lo or BranchState("delete_leftover", br, tip, int(m[-1]["number"]))
    return first_lo or BranchState("new_cycle", target, None, None)


def inspect_branch_state(
    repo: Path,
    gh: Gh | None = None,
    git_runner: GitRunner = run_git,
    *,
    run_date: date | str | None = None,
) -> BranchState:
    gh_fn: Gh = gh if gh is not None else (lambda args: run_gh(args, cwd=repo))
    return decide_branch_state(
        read_remote_tips(repo, git_runner), list_pull_requests(gh_fn), run_date=run_date
    )


def delete_leftover_branch(repo: Path, branch: str, git_runner: GitRunner = run_git) -> None:
    resolve_branch(branch, error_cls=BranchStateError)
    ref = f"refs/heads/{branch}"
    if git_runner(repo, ["ls-remote", "--heads", "origin", ref]).strip():
        git_runner(repo, ["push", "origin", "--delete", ref])
    if git_runner(repo, ["branch", "--list", branch]).strip():
        git_runner(repo, ["branch", "-D", branch])


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inspect snapshot publish branch state.")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--run-date", default=None)
    parser.add_argument("--delete-leftover", action="store_true")
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None, gh: Gh | None = None, git_runner: GitRunner = run_git
) -> int:
    args = parse_args(argv)
    try:
        state = inspect_branch_state(args.repo, gh, git_runner, run_date=args.run_date)
        if args.delete_leftover and state.action == "delete_leftover":
            delete_leftover_branch(args.repo, state.branch, git_runner=git_runner)
    except BranchStateError as error:
        print(f"refresh-branch-state: {error}", file=sys.stderr)
        return 1
    print(json.dumps(asdict(state)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
