import argparse
import os
import runpy
import shlex
import subprocess  # nosec B404
import sys
from collections.abc import Callable
from pathlib import Path

DEVELOP = "refs/remotes/origin/develop"
Runner = Callable[[list[str], Path], bytes]
preserve = runpy.run_path(str(Path(__file__).with_name("cleanup-preserve.py")))
ALLOWED_IGNORED_NAMES = preserve["ALLOWED_IGNORED_NAMES"]
SAVED_AGENT_RUN_FILES = preserve["SAVED_AGENT_RUN_FILES"]
AGENT_RUN_FILES = preserve["AGENT_RUN_FILES"]
inputs = runpy.run_path(str(Path(__file__).with_name("cleanup-inputs.py")))
HEADS, StopCleanup, require = inputs["HEADS"], inputs["StopCleanup"], inputs["require"]
is_protected, read_pull_request = inputs["is_protected"], inputs["read_pull_request"]
read_run_log, list_orca_worktrees = inputs["read_run_log"], inputs["list_orca_worktrees"]
load_entries, busy_worktrees = inputs["load_entries"], inputs["busy_worktrees"]
rule_run_branches = inputs["rule_run_branches"]


def run_command(args: list[str], cwd: Path) -> bytes:
    result = subprocess.run(args, cwd=cwd, capture_output=True, check=False)  # nosec B603
    require(
        result.returncode == 0, f"{shlex.join(args)} failed: {os.fsdecode(result.stderr).strip()}"
    )
    return result.stdout


def git(cwd: Path, *args: str) -> str:
    return os.fsdecode(run_command(["git", *args], cwd))


def list_git_worktrees(cwd: Path) -> dict[str, str]:
    worktrees = {}
    for block in git(cwd, "worktree", "list", "--porcelain").strip().split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        worktrees[os.path.realpath(fields["worktree"])] = fields.get("branch", "").removeprefix(
            HEADS
        )
    return worktrees


def require_saved(root: Path, commit: str, reviewed: str, label: str) -> None:
    unsaved = git(root, "rev-list", "--max-count=1", commit, "--not", reviewed, DEVELOP).strip()
    trees = git(root, "rev-parse", f"{commit}^{{tree}}", f"{reviewed}^{{tree}}").split()
    require(
        not unsaved or trees[0] == trees[1],
        f"{label} has commits outside the reviewed head and origin/develop",
    )


def check_worktree_files(path: str) -> list[str]:
    status = git(
        Path(path),
        "--no-optional-locks",
        "status",
        "--porcelain",
        "-z",
        "--ignored",
        "--untracked-files=all",
    )
    notes: list[str] = []
    for item in filter(None, status.split("\0")):
        require(item.startswith("!! "), f"uncommitted file in {path}: {item}")
        name = item.removeprefix("!! ")
        if ALLOWED_IGNORED_NAMES.intersection(name.split("/")):
            continue
        require(
            AGENT_RUN_FILES.fullmatch(name),
            f"ignored file outside the allow-list in {path}: {name}",
        )
        if not SAVED_AGENT_RUN_FILES.fullmatch(name):
            notes.append(name)
    return sorted(notes)


def changed_lines(root: Path, old: str, new: str, files: list[str]) -> list[bytes]:
    options = ["--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--text"]
    diff = run_command(["git", "diff", *options, old, new, "--", *files], root)
    lines, in_hunk = [], False
    for line in diff.split(b"\n"):
        if line.startswith((b"diff --git ", b"@@ ")):
            in_hunk = line.startswith(b"@@ ")
        elif in_hunk and line.startswith((b"+", b"-")):
            lines.append(line)
    return lines


def check_merge(root: Path, reviewed: str, merge: str) -> None:
    before = f"{merge}^1"
    base = git(root, "merge-base", reviewed, before).strip()
    files = git(root, "diff", "--name-only", "--no-renames", "-z", base, reviewed).split("\0")[:-1]
    same = changed_lines(root, before, merge, files) == changed_lines(root, base, reviewed, files)
    require(same, f"merge {merge} does not match the pull request's own change")


def plan_cleanup(
    pr: int, external: Runner, cwd: Path
) -> tuple[Path, list[list[str]], dict[str, list[str]]]:
    git(cwd, "fetch", "origin")
    current = os.path.realpath(git(cwd, "rev-parse", "--show-toplevel").strip())
    worktrees = list_git_worktrees(cwd)
    root = Path(next(iter(worktrees)))
    head, reviewed, merge = read_pull_request(pr, external, root)
    run_log = root / ".agent-runs" / "run-log.jsonl"
    entries = load_entries(run_log)
    paths, branches = read_run_log(run_log, pr)
    busy = busy_worktrees(entries, pr)
    logged = rule_run_branches(entries, pr)
    orca = list_orca_worktrees(external, root)
    branches |= {head} | {worktrees.get(path, "") for path in paths}
    branches = {branch for branch in branches if branch and not is_protected(branch)}
    paths |= {
        path
        for found in (worktrees, orca)
        for path, branch in found.items()
        if branch in branches and not (path in busy and branch in logged)
    }
    branches -= {
        worktrees[path] for path in busy if path in worktrees and worktrees[path] in logged
    }
    commands = []
    notes: dict[str, list[str]] = {}
    for path in sorted(paths):
        if path not in worktrees and path not in orca and not os.path.lexists(path):
            continue
        require(
            path in worktrees and worktrees[path] == orca.get(path),
            f"Orca and git disagree about {path}",
        )
        require(path != str(root), f"the main checkout is never removed: {path}")
        require(path != current, f"running inside a worktree to remove: {path}")
        found = check_worktree_files(path)
        if found:
            notes[path] = found
        require_saved(
            root,
            git(Path(path), "rev-parse", "HEAD").strip(),
            reviewed,
            f"{path} ({worktrees[path]})",
        )
        commands.append(["orca", "worktree", "rm", "--worktree", f"path:{path}"])
    check_merge(root, reviewed, merge)
    if remote := git(root, "ls-remote", "origin", HEADS + head).split():
        require_saved(root, remote[0], reviewed, f"origin/{head}")
        commands.append(["git", "push", "origin", "--delete", head])
    refs = git(root, "for-each-ref", "--format=%(refname) %(objectname)", HEADS)
    tips = dict(line.split(" ") for line in refs.splitlines())
    for branch in sorted(name for name in branches if HEADS + name in tips):
        require_saved(root, tips[HEADS + branch], reviewed, branch)
        commands.append(["git", "branch", "-D", branch])
    return root, commands, notes


def main(
    argv: list[str] | None = None,
    external: Runner = run_command,
    cwd: Path | None = None,
    archive_root: Path | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="cleanup-pr-branches.py")
    parser.add_argument("pr", type=int)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    commands: list[list[str]] = []
    try:
        root, commands, notes = plan_cleanup(args.pr, external, cwd or Path.cwd())
        if args.apply:
            preserve["apply_notes"](notes, args.pr, StopCleanup, archive_root)
        for command in list(commands) if args.apply else []:
            (external if command[0] == "orca" else run_command)(command, root)
            print(f"done: {shlex.join(commands.pop(0))}")
    except (StopCleanup, OSError, ValueError) as exc:
        left = "".join(f"\n  {shlex.join(command)}" for command in commands)
        print(
            f"STOP: {exc}\nNot done:{left or ' nothing was removed'}\nAsk the user before continuing.",
            file=sys.stderr,
        )
        return 1
    if not args.apply:
        for path, names in notes.items():
            print(f"Notes that would be lost in {path}: {', '.join(names)}")
        print(
            "Dry run, nothing removed. --apply would run:", *map(shlex.join, commands), sep="\n  "
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
