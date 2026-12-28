import runpy
import subprocess  # nosec B404
import sys
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SUBJECT_RE = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))["SUBJECT_RE"]
BRANCH_RE = runpy.run_path(str(HARNESS_DIR / "hook-git-guards.py"))["BRANCH_RE"]
PROTECTED_BRANCHES = ("develop", "main")
USAGE = "usage: git-hook-checks.py commit-msg <message-file> | pre-push"


def git_output(*args: str) -> str:
    done = subprocess.run(  # nosec B603, B607
        ["git", *args], capture_output=True, text=True, check=False
    )
    return done.stdout.strip()


def subject_problems(message_file: str) -> list[str]:
    message = Path(message_file).read_text(encoding="utf-8")
    subject = next((line for line in message.split("\n") if line.strip(" \t\r")), "")
    if SUBJECT_RE.fullmatch(subject):
        return []
    return [f"commit subject {subject!r} is not '[feature|bug|fix|chore] Description'"]


def ref_problems(line: str, head: str) -> list[str]:
    _, local_sha, remote_ref, _ = line.split()
    if not remote_ref.startswith("refs/heads/"):
        return []
    branch = remote_ref.removeprefix("refs/heads/")
    if branch in PROTECTED_BRANCHES:
        return [f"direct push to {branch} is refused; open a pull request into develop"]
    if not local_sha.strip("0"):
        return []
    problems = []
    if not BRANCH_RE.fullmatch(branch):
        problems.append(f"branch {branch} is not named <type>/<description>")
    if local_sha != head:
        problems.append(f"{branch} must be pushed from the checked-out HEAD, which the gate checks")
    return problems


def pre_push_problems(lines: list[str]) -> list[str]:
    head = git_output("rev-parse", "HEAD")
    return [problem for line in lines if line.strip() for problem in ref_problems(line, head)]


def main(argv: list[str]) -> int:
    if argv == ["pre-push"]:
        problems = pre_push_problems(sys.stdin.read().splitlines())
    elif len(argv) == 2 and argv[0] == "commit-msg":
        problems = subject_problems(argv[1])
    else:
        print(USAGE, file=sys.stderr)
        return 2
    for problem in problems:
        print(f"refused: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
