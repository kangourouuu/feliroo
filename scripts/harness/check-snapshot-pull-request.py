import argparse
import re
import sys
from pathlib import Path, PurePosixPath

SNAPSHOT_PREFIX = "data/snapshots/"
HEADER_RE = re.compile(r'diff --git ("a/[^"]+"|a/.+?) ("b/[^"]+"|b/.+)')


def unquote_path(token: str, prefix: str) -> str:
    value = token[1:-1] if token.startswith('"') else token
    return value.removeprefix(prefix)


def parse_changed_paths(diff_text: str) -> list[str]:
    paths: dict[str, None] = {}
    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            match = HEADER_RE.fullmatch(line)
            if not match:
                raise ValueError(f"malformed diff header: {line}")
            paths[unquote_path(match.group(1), "a/")] = None
            paths[unquote_path(match.group(2), "b/")] = None
    if diff_text.strip() and not paths:
        raise ValueError("malformed diff: missing diff --git header")
    return list(paths)


def is_snapshot_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return (
        path.startswith(SNAPSHOT_PREFIX) and len(path) > len(SNAPSHOT_PREFIX) and ".." not in parts
    )


def read_diff(source: str) -> str | None:
    if source == "-":
        return sys.stdin.read()
    try:
        return Path(source).read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"missing file: {source}", file=sys.stderr)
        return None
    except OSError, UnicodeDecodeError:
        print(f"unreadable file: {source}", file=sys.stderr)
        return None


def check_diff(diff_text: str) -> tuple[int, list[str]]:
    paths = parse_changed_paths(diff_text)
    if not paths:
        return 1, ["no changed files in diff"]
    bad = [path for path in paths if not is_snapshot_path(path)]
    if bad:
        return 1, [f"outside {SNAPSHOT_PREFIX}: {path}" for path in bad]
    return 0, [f"ok: {len(paths)} snapshot file(s) changed"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-snapshot-pull-request.py")
    parser.add_argument("diff_file", nargs="?", default="-")
    source = parser.parse_args(argv).diff_file
    diff_text = read_diff(source)
    if diff_text is None:
        return 2
    try:
        code, messages = check_diff(diff_text)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    print("\n".join(messages))
    return code


if __name__ == "__main__":
    sys.exit(main())
