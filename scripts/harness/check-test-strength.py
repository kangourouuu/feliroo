import argparse
import ast
import contextlib
import io
import os
import random
import re
import runpy
import signal
import sys
import tempfile
import time
import tokenize
from collections.abc import Iterator
from itertools import accumulate
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple

selection = runpy.run_path(str(Path(__file__).with_name("select-tests.py")))
trials = runpy.run_path(str(Path(__file__).with_name("try-code-changes.py")))
CODE_DIR: tuple[str, ...] = selection["CODE_DIR"]
git = trials["git"]
HUNK = re.compile(r"(?m)^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
LONGEST_TEXT = 100
LEFT_OUT = "tests left out because they fail without a change"
UNSTABLE = "tests left out because their result does not repeat"
SLOW = "tests that ran out of time without a change"
NO_LINE = "changed files with no line to try"
MAIN_LINES = ("__name__ == '__main__'", "'__main__' == __name__")
Paths = dict[str, str]


class Change(NamedTuple):
    path: str
    line: int
    column: int
    label: str
    content: bytes


def is_checked(path: str) -> bool:
    support = PurePosixPath(path).match("test_*.py") or path.endswith("-test-support.py")
    return path.endswith(".py") and "fixtures" not in PurePosixPath(path).parts and not support


def list_changed_paths(root: Path, base: str, head: str) -> Paths:
    options = ("--name-status", "-z", "--find-renames", "--diff-filter=d")
    fields = iter(git(root, "diff", *options, base, head, "--", *CODE_DIR).split("\0"))
    changed = {}
    for status in fields:
        if status:
            old = next(fields)
            new = next(fields) if status[0] == "R" else old
            changed[new] = "" if status[0] == "A" else old
    return changed


def list_changed_lines(root: Path, old: str, new: str) -> set[int]:
    options = ("--unified=0", "--text", "--no-color", "--no-ext-diff", "--no-textconv")
    lines: set[int] = set()
    for start, count in HUNK.findall(git(root, "diff", *options, old, new)):
        lines |= set(range(int(start), int(start) + int(count or 1)))
    return lines


def find_edits(tree: ast.AST) -> Iterator[tuple[ast.expr | ast.stmt, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.If | ast.IfExp | ast.While):
            if ast.unparse(node.test) not in MAIN_LINES:
                yield node.test, "invert"
        elif isinstance(node, ast.comprehension):
            yield from ((test, "invert") for test in node.ifs)
        elif isinstance(node, ast.match_case) and node.guard:
            yield node.guard, "invert"
        elif isinstance(node, ast.Expr | ast.AugAssign) and isinstance(node.value, ast.Call):
            yield node, "delete"


def find_changes(path: str, source: bytes, changed: set[int] | None) -> Iterator[Change]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return
    encoding = tokenize.detect_encoding(io.BytesIO(source).readline)[0]
    source = source.decode(encoding).encode("utf-8")
    starts = [0, *accumulate(map(len, source.splitlines(keepends=True)))]
    for node, action in find_edits(tree):
        last = node.end_lineno or node.lineno
        span = range(node.lineno, last + 1)
        lines = [line for line in span if changed is None or line in changed]
        if lines:
            start = starts[node.lineno - 1] + node.col_offset
            end = starts[last - 1] + (node.end_col_offset or 0)
            old = source[start:end]
            new = b"pass" if action == "delete" else b"(not (" + old + b"))"
            text = " ".join(old.decode("utf-8").split())
            label = f"{action} {text[:LONGEST_TEXT]}{'...' if len(text) > LONGEST_TEXT else ''}"
            content = (source[:start] + new + source[end:]).decode("utf-8").encode(encoding)
            yield Change(path, lines[0], node.col_offset, label, content)


def as_data(line: str) -> str:
    plain = "".join(char if " " <= char <= "~" else ascii(char)[1:-1] for char in line)
    return plain.replace("##[", "## [")


def find_all_changes(root: Path, base: str, head: str, copy: Path, paths: Paths) -> list[Change]:
    changes: list[Change] = []
    for path, old in paths.items():
        lines = list_changed_lines(root, f"{base}:{old}", f"{head}:{path}") if old else None
        if not (copy / path).is_symlink():
            changes += find_changes(path, (copy / path).read_bytes(), lines)
    return sorted(changes)


def format_report(changes: list[Change], outcomes: list[Any], notes: dict[str, list[str]]) -> str:
    names = ("NO_TEST", "UNNOTICED", "NOT_VALID", "NOTICED")
    sections: dict[str, list[str]] = {trials[name]: [] for name in names}
    sections |= notes | {trials["NOT_TRIED"]: []}
    untried = [trials["Outcome"](trials["NOT_TRIED"])] * (len(changes) - len(outcomes))
    for change, outcome in sorted(zip(changes, [*outcomes, *untried], strict=True)):
        entry = f"{change.path}:{change.line}: {change.label}"
        sections[outcome.result].append(f"{entry} ({outcome.test})" if outcome.test else entry)
    lines = []
    for title, entries in sections.items():
        lines += [f"{title}: {len(entries)}", *(f"- {entry}" for entry in entries)]
    return "".join(f"{as_data(line)}\n" for line in lines)


def check(root: Path, base: str, head: str, temp: Path, args: argparse.Namespace) -> str:
    start = time.monotonic()
    changed = list_changed_paths(root, base, head)
    paths = {path: changed[path] for path in sorted(changed) if is_checked(path)}
    if not paths:
        return "no Python code to check\n"
    copy = temp / "copy"
    trials["copy_commit"](root, head, copy)
    changes = find_all_changes(root, base, head, copy, paths)
    untouched = sorted(paths.keys() - {change.path for change in changes})
    random.Random(head).shuffle(changes)  # nosec B311
    links = selection["build_links"](copy)
    items = []
    for change in changes[: args.limit]:
        tests = selection["select_tests"](links, change.path)
        tests.sort(key=lambda test: test not in changed)
        items.append(trials["Trial"](change.path, change.content, tests))
    deadline = start + args.minutes * 60
    results = trials["try_changes"](copy, items, args.jobs, deadline)
    notes = {LEFT_OUT: results.failing, UNSTABLE: results.unstable, SLOW: results.slow}
    report = format_report(changes, results.outcomes, notes | {NO_LINE: untouched})
    seconds = time.monotonic() - start
    return f"{report}checked {head} against {base} in {seconds:.0f} seconds\n"


def remove_folder(temp: tempfile.TemporaryDirectory[str]) -> None:
    for pause in (0.2, 1, 5, 0):
        with contextlib.suppress(OSError):
            temp.cleanup()
            return
        time.sleep(pause)
    print(as_data(f"cannot remove {temp.name}"))


def publish(report: str) -> None:
    print(report, end="", flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8", newline="\n") as file:
            file.write(f"```text\n{report}```\n")


def stop_run(number: int, _: object) -> None:
    sys.exit(128 + number)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-test-strength.py")
    parser.add_argument("--base", default="origin/develop")
    parser.add_argument("--limit", type=int, default=10, help="changes to try")
    parser.add_argument("--minutes", type=float, default=10, help="time for the whole run")
    parser.add_argument("--jobs", type=int, default=4, help="changes tried at the same time")
    args = parser.parse_args(argv)
    root = Path(git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
    head = git(root, "rev-parse", "--verify", "HEAD").strip()
    base = git(root, "merge-base", args.base, head).strip()
    temp = tempfile.TemporaryDirectory(prefix="test-strength-", delete=False)
    try:
        publish(check(root, base, head, Path(temp.name).resolve(), args))
    finally:
        remove_folder(temp)
    return 0


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop_run)
    if sys.platform != "win32" and signal.getsignal(signal.SIGHUP) == signal.SIG_DFL:
        signal.signal(signal.SIGHUP, stop_run)
    sys.exit(main())
