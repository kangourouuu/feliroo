import re
import runpy
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TRUSTED_ASSOCIATIONS = ("OWNER", "MEMBER", "COLLABORATOR")
VERDICT_RE = re.compile(r"(?i:\A\W*(?:PASS|CHANGES NEEDED)\b)|CHANGES NEEDED")
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
RUN_ID_RE = re.compile(r"/actions/runs/(\d+)(?:/|[?#]|$)")
FINDING_PARSER = runpy.run_path(f"{REPO_ROOT}/scripts/harness/finding-parser.py")
visible_lines, finding_lines, finding_locations = map(
    FINDING_PARSER.__getitem__, ("visible_lines", "finding_lines", "finding_locations")
)


def newest_verdict(pr: dict[str, list[dict[str, str]]]) -> str:
    return max(
        (
            c
            for c in pr["comments"]
            if c.get("authorAssociation") in TRUSTED_ASSOCIATIONS
            and VERDICT_RE.search(c.get("body", ""))
        ),
        key=lambda c: c.get("createdAt", ""),
        default={},
    ).get("body", "")


def names_head(verdict: str, head: str) -> bool:
    reviewed = [line for line in verdict.splitlines() if "reviewed commit" in line.lower()]
    return head in ("\n".join(reviewed) if reviewed else verdict)


def has_reviewed_commit(verdict: str, head: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-fA-F]{40}", head)) and any(
        not fenced and line.lower().startswith("reviewed commit") and head in line
        for line, fenced in visible_lines(verdict)
    )


def diff_locations(diff: str) -> dict:
    files: dict[str, set[int]] = {}
    paths: list[str | None] = [None, None]
    numbers, remaining = [0, 0], [0, 0]

    def record(index: int) -> None:
        if path := paths[index]:
            files.setdefault(path, set()).add(numbers[index])

    for line in diff.splitlines():
        if line.startswith("diff --git "):
            remaining = [0, 0]
            continue
        if match := HUNK_RE.match(line):
            numbers = [int(match[1]), int(match[3])]
            remaining = [int(match[2] or 1), int(match[4] or 1)]
            continue
        if any(remaining):
            side = int(line.startswith("+")) if line.startswith(("+", "-")) else -1
            if side >= 0 and remaining[side]:
                record(side)
                numbers[side] += 1
                remaining[side] -= 1
            elif (line == "" or line.startswith(" ")) and all(remaining):
                for side in range(2):
                    record(side)
                numbers = [number + 1 for number in numbers]
                remaining = [count - 1 for count in remaining]
            continue
        if line.startswith(("--- ", "+++ ")):
            side = int(line.startswith("+++ "))
            path = line[4:].removeprefix(("a/", "b/")[side]).strip()
            paths[side] = None if path == "/dev/null" else path
            if side:
                files.update((path, set()) for path in paths if path)
    return files


def check_location(location: tuple[str, int, int], files: dict, root: Path) -> tuple[bool, bool]:
    path, start, end = location
    target = (root / path).resolve()
    if start < 1 or end < start or not target.is_relative_to(root.resolve()):
        return False, False
    diff_lines = files.get(path, set())
    valid = all(line in diff_lines for line in range(start, end + 1))
    if target.is_file():
        valid |= end <= len(target.read_text(encoding="utf-8").splitlines())
    touched = path in files and valid
    return valid, touched


def check_run_id(check: dict) -> int | None:
    link = check.get("link")
    if not isinstance(link, str):
        return None
    match = RUN_ID_RE.search(link)
    return int(match[1]) if match else None


def latest_checks(checks: list[dict]) -> list[dict]:
    by_name: dict[str, list[tuple[dict, int | None]]] = {}
    for check in checks:
        name = check.get("name")
        if not isinstance(name, str) or not name:
            return list(checks)
        by_name.setdefault(name, []).append((check, check_run_id(check)))
    newest: dict[str, int] = {}
    for name, entries in by_name.items():
        if len(entries) > 1:
            ids = [run_id for _, run_id in entries if run_id is not None]
            if len(ids) != len(entries):
                return list(checks)
            newest[name] = max(ids)
    return [
        check
        for check in checks
        if (name := check.get("name")) not in newest or check_run_id(check) == newest[name]
    ]
