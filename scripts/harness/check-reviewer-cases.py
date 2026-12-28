import argparse
import json
import os
import re
import subprocess  # nosec B404
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CASES_DIR = REPO_ROOT / "evals" / "reviewer-live"
HASH_RE = re.compile(r"[0-9a-f]{40}")
CASE_KEYS = {"pr", "base", "reviewed"}
FINDING_KEYS = {"file", "line", "kind", "summary", "corrected_by"}
KINDS = (
    "wrong logic",
    "untested rule",
    "CI permission",
    "broken fixture",
    "contradicting document",
    "wrong data",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def run_git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=root, check=False, capture_output=True
    )


def git(root: Path, *args: str) -> bytes:
    done = run_git(root, *args)
    message = os.fsdecode(done.stderr).strip()
    require(done.returncode == 0, f"git {' '.join(args)} failed: {message}")
    return done.stdout


def read_object(path: Path, keys: set[str]) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(data, dict), f"{path.name} must be a JSON object")
    require_keys(data, keys, path.name)
    return data


def require_keys(data: dict, keys: set[str], label: str) -> None:
    different = ", ".join(sorted(keys ^ data.keys()))
    require(not different, f"{label} has missing or unknown keys: {different}")


def require_hash(value: object, label: str) -> None:
    valid = isinstance(value, str) and HASH_RE.fullmatch(value) is not None
    require(valid, f"{label} must be a full commit hash")


def read_case(folder: Path) -> dict:
    case = read_object(folder / "case.json", CASE_KEYS)
    pr = case["pr"]
    named = type(pr) is int and pr > 0 and folder.name == f"pr-{pr}"
    require(named, "the folder name must be pr- and the number in pr")
    require_hash(case["base"], "base")
    require_hash(case["reviewed"], "reviewed")
    return case


def read_findings(folder: Path) -> list[dict]:
    path = folder / "expected.json"
    expected = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(expected, dict), "expected.json must be a JSON object")
    verdict = expected.get("verdict")
    if verdict == "PASS":
        require("findings" not in expected, "a clean case must not list findings")
        require_keys(expected, {"verdict"}, path.name)
        return []
    require(verdict == "CHANGES NEEDED", f"unknown verdict: {verdict!r}")
    require_keys(expected, {"verdict", "findings"}, path.name)
    findings = expected["findings"]
    require(isinstance(findings, list) and bool(findings), "findings must be a non-empty list")
    for finding in findings:
        require(isinstance(finding, dict), "each entry in findings must be a JSON object")
        require_keys(finding, FINDING_KEYS, "a finding")
        for key in ("file", "summary"):
            value = finding[key]
            require(isinstance(value, str) and bool(value.strip()), f"{key} must have text")
        line = finding["line"]
        require(type(line) is int and line > 0, "line must be a positive integer")
        require(finding["kind"] in KINDS, f"unknown kind: {finding['kind']!r}")
        require_hash(finding["corrected_by"], "corrected_by")
    return findings


def fetch_heads(root: Path, names: list[str]) -> set[str]:
    fetch = ("fetch", "--quiet", "--no-tags", "origin")
    numbers = {name: name.removeprefix("pr-") for name in names}
    refs = {name: f"+refs/pull/{n}/head:refs/reviewer-cases/{n}" for name, n in numbers.items()}
    if not refs or run_git(root, *fetch, *refs.values()).returncode == 0:
        return set()
    return {name for name, ref in refs.items() if run_git(root, *fetch, ref).returncode != 0}


def require_commit(root: Path, commit: str, pr: int, label: str, fetched: bool) -> None:
    found = run_git(root, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0
    unreachable = "is not on develop or in the head of a pull request in the set"
    problem = unreachable if fetched else "cannot be read; run with --fetch"
    require(found, f"{label} {commit} of PR #{pr} {problem}")


def is_ancestor(root: Path, older: str, newer: str) -> bool:
    return run_git(root, "merge-base", "--is-ancestor", older, newer).returncode == 0


def check_place(root: Path, reviewed: str, changed: set[str], finding: dict) -> None:
    name, line = finding["file"], finding["line"]
    require(name in changed, f"{name} is not changed by the diff")
    shown = run_git(root, "show", f"{reviewed}:{name}")
    require(shown.returncode == 0, f"{name} is not in the reviewed commit")
    count = len(shown.stdout.splitlines())
    require(line <= count, f"{name} has {count} lines, so line {line} does not exist")


def check_case(folder: Path, root: Path, fetched: bool, unfetched: set[str]) -> int:
    case, findings = read_case(folder), read_findings(folder)
    pr, base, reviewed = case["pr"], case["base"], case["reviewed"]
    require(folder.name not in unfetched, f"the head of PR #{pr} cannot be fetched")
    require_commit(root, base, pr, "base", fetched)
    require_commit(root, reviewed, pr, "reviewed", fetched)
    before = base != reviewed and is_ancestor(root, base, reviewed)
    require(before, "base must come before the reviewed commit")
    names = git(root, "diff", "--name-only", "--no-renames", "-z", base, reviewed)
    changed = {os.fsdecode(name) for name in names.split(b"\0") if name}
    for finding in findings:
        check_place(root, reviewed, changed, finding)
        fixed = finding["corrected_by"]
        require_commit(root, fixed, pr, "corrected_by", fetched)
        later = not is_ancestor(root, fixed, reviewed)
        require(later, f"corrected_by {fixed} must not be part of the reviewed commit")
    return len(findings)


def main(argv: list[str] | None = None, cases_dir: Path = CASES_DIR, root: Path = REPO_ROOT) -> int:
    parser = argparse.ArgumentParser(prog="check-reviewer-cases.py")
    parser.add_argument(
        "--fetch", action="store_true", help="fetch each pull request into refs/reviewer-cases/"
    )
    args = parser.parse_args(argv)
    folders = [path for path in cases_dir.iterdir() if path.is_dir()] if cases_dir.is_dir() else []
    unfetched = fetch_heads(root, [path.name for path in folders]) if args.fetch else set()
    counts: list[int] = []
    for folder in sorted(folders, key=lambda path: (len(path.name), path.name)):
        try:
            counts.append(check_case(folder, root, args.fetch, unfetched))
            print(f"ok {folder.name}: {counts[-1]} findings")
        except (OSError, ValueError) as error:
            print(f"FAIL {folder.name}: {error}")
    defects = sum(count > 0 for count in counts)
    failed = len(folders) - len(counts)
    print(f"{defects} defect, {len(counts) - defects} clean, {failed} failed")
    return 0 if counts and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
