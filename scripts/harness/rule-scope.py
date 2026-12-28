import argparse
import json
import runpy
import sys
from pathlib import Path, PurePosixPath
from typing import Any, NoReturn

HARNESS_DIR = Path(__file__).resolve().parent
TRUSTED_ASSOCIATIONS: tuple[str, ...] = runpy.run_path(str(HARNESS_DIR / "review-checks.py"))[
    "TRUSTED_ASSOCIATIONS"
]
PARSE_RULE = runpy.run_path(str(HARNESS_DIR / "sync-agent-rules.py"))["parse_rule"]
NO_VERDICT = "no trusted CHANGES NEEDED comment"
MALFORMED = "comments file is malformed"
MAX_BULLETS = 20
MAX_LINES = 200


def fail(code: int, message: str) -> NoReturn:
    print(message, file=sys.stderr)
    sys.exit(code)


def read_comments(path: Path) -> list[Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        fail(2, "cannot read comments file")
    if not text.strip():
        fail(2, "comments file is empty")
    try:
        data = json.loads(text)
    except ValueError, RecursionError:
        fail(2, MALFORMED)
    comments = data.get("comments") if isinstance(data, dict) else None
    if not isinstance(comments, list) or not all(
        isinstance(item, dict) and isinstance(item.get("body"), str) for item in comments
    ):
        fail(2, MALFORMED)
    return comments


def has_trusted_changes_needed(comments: list[dict[str, Any]]) -> bool:
    return any(
        item.get("authorAssociation") in TRUSTED_ASSOCIATIONS
        and item["body"].split("\n", 1)[0].rstrip(" \t\r") == "CHANGES NEEDED"
        for item in comments
    )


def trigger(args: argparse.Namespace) -> int:
    if has_trusted_changes_needed(read_comments(Path(args.comments_file))):
        return 0
    print(NO_VERDICT)
    return 1


def list_rule_files(folder: Path) -> list[Path]:
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        fail(2, "rules folder cannot be read")
    return [path for path in entries if path.name.endswith(".md")]


def load_rules(rules_dir: str) -> list[tuple[str, list[str], str]]:
    folder = Path(rules_dir)
    if not folder.is_dir():
        fail(2, "rules folder not found")
    rules: list[tuple[str, list[str], str]] = []
    for path in list_rule_files(folder):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError, UnicodeDecodeError:
            fail(2, f"{path.name}: cannot read rule file")
        try:
            globs, _ = PARSE_RULE(text, path.name)
        except ValueError as error:
            fail(2, str(error))
        rules.append((path.name, globs, text))
    return rules


def match(args: argparse.Namespace) -> int:
    rules = load_rules(args.rules_dir)
    for path in args.paths:
        posix_path = PurePosixPath(path)
        for name, globs, _ in rules:
            if any(posix_path.full_match(glob) for glob in globs):
                print(f"{path}\t{name}")
    return 0


def check(args: argparse.Namespace) -> int:
    flagged = False
    for name, _, text in load_rules(args.rules_dir):
        lines = text.splitlines()
        if sum(line.startswith("- ") for line in lines) > MAX_BULLETS:
            print(f"{name}\tmore than {MAX_BULLETS} bullets")
            flagged = True
        if len(lines) >= MAX_LINES:
            print(f"{name}\t{MAX_LINES} or more lines")
            flagged = True
    return 1 if flagged else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rule-scope.py")
    commands = parser.add_subparsers(dest="command", required=True)
    trigger_parser = commands.add_parser("trigger")
    trigger_parser.add_argument("comments_file")
    trigger_parser.set_defaults(handler=trigger)
    match_parser = commands.add_parser("match")
    match_parser.add_argument("--rules-dir", required=True)
    match_parser.add_argument("paths", nargs="+")
    match_parser.set_defaults(handler=match)
    check_parser = commands.add_parser("check")
    check_parser.add_argument("--rules-dir", required=True)
    check_parser.set_defaults(handler=check)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
