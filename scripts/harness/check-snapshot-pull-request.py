import argparse
import sys
from pathlib import Path, PurePosixPath

SNAPSHOT_PREFIX = "data/snapshots/"
SNAPSHOT_PARTS = ("data", "snapshots")


def find_closing_quote(text: str) -> int:
    index = 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == '"':
            return index
        index += 1
    return -1


def unquote_token(token: str) -> str:
    if len(token) >= 2 and token.startswith('"') and token.endswith('"'):
        return token[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return token


def strip_git_prefix(token: str, prefix: str, header_line: str) -> str:
    if token.startswith('"') and find_closing_quote(token) != len(token) - 1:
        raise ValueError(f"malformed diff header: {header_line}")
    value = unquote_token(token)
    if not value.startswith(prefix):
        raise ValueError(f"malformed diff header: {header_line}")
    return value.removeprefix(prefix)


def parse_git_header_candidates(header_line: str) -> list[tuple[str, str]]:
    rest = header_line[len("diff --git ") :]
    if rest.startswith('"'):
        end = find_closing_quote(rest)
        if end < 0 or not rest[end + 1 :].startswith(" "):
            raise ValueError(f"malformed diff header: {header_line}")
        a_path = strip_git_prefix(rest[: end + 1], "a/", header_line)
        b_path = strip_git_prefix(rest[end + 2 :], "b/", header_line)
        return [(a_path, b_path)]
    if rest.endswith('"') and ' "b/' in rest:
        idx = rest.find(' "b/')
        a_path = strip_git_prefix(rest[:idx], "a/", header_line)
        b_path = strip_git_prefix(rest[idx + 1 :], "b/", header_line)
        return [(a_path, b_path)]
    if not rest.startswith("a/"):
        raise ValueError(f"malformed diff header: {header_line}")
    candidates = []
    start = 2
    while (idx := rest.find(" b/", start)) != -1:
        candidates.append((rest[2:idx], rest[idx + 3 :]))
        start = idx + 1
    if not candidates:
        raise ValueError(f"malformed diff header: {header_line}")
    return candidates


def parse_prefixed_header(entry: str, prefix: str) -> str | None:
    if entry == "/dev/null":
        return None
    value = unquote_token(entry.removesuffix("\t"))
    if not value.startswith(prefix):
        raise ValueError(f"malformed diff header: {entry}")
    return value.removeprefix(prefix)


def resolve_section_paths(section: list[str]) -> tuple[str, str]:
    header = section[0]
    candidates = parse_git_header_candidates(header)
    from_path: str | None = None
    to_path: str | None = None
    minus_path: str | None = None
    plus_path: str | None = None
    for line in section[1:]:
        if line.startswith(("rename from ", "copy from ")):
            from_path = unquote_token(line.split(" ", 2)[2])
        elif line.startswith(("rename to ", "copy to ")):
            to_path = unquote_token(line.split(" ", 2)[2])
        elif line.startswith("--- "):
            minus_path = parse_prefixed_header(line[4:], "a/")
        elif line.startswith("+++ "):
            plus_path = parse_prefixed_header(line[4:], "b/")
    pair_hint: tuple[str, str] | None = None
    if from_path is not None and to_path is not None:
        pair_hint = (from_path, to_path)
    elif minus_path is not None and plus_path is not None:
        pair_hint = (minus_path, plus_path)
    if pair_hint is not None:
        if pair_hint not in candidates:
            raise ValueError(f"malformed diff header: {header}")
        pair = pair_hint
    elif len(candidates) == 1:
        pair = candidates[0]
    else:
        equal = [(old, new) for old, new in candidates if old == new]
        if len(equal) != 1:
            raise ValueError(f"malformed diff header: {header}")
        pair = equal[0]
    if (minus_path is not None and minus_path != pair[0]) or (
        plus_path is not None and plus_path != pair[1]
    ):
        raise ValueError(f"malformed diff header: {header}")
    return pair


def split_sections(diff_text: str) -> list[list[str]]:
    if not diff_text.strip():
        return []
    sections: list[list[str]] = []
    in_hunk = False
    for line in diff_text.split("\n"):
        if line == "" and not sections:
            continue
        if line.startswith("diff --git "):
            sections.append([line])
            in_hunk = False
        elif line.startswith("diff --git"):
            raise ValueError(f"malformed diff header: {line}")
        elif not sections:
            raise ValueError("malformed diff: missing diff --git header")
        elif not in_hunk and line.startswith("@@ "):
            in_hunk = True
        elif not in_hunk:
            sections[-1].append(line)
    return sections


def parse_changed_paths(diff_text: str) -> list[str]:
    paths: dict[str, None] = {}
    for section in split_sections(diff_text):
        old_path, new_path = resolve_section_paths(section)
        paths[old_path] = None
        paths[new_path] = None
    return list(paths)


def is_snapshot_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    raw_parts = path.split("/")
    return (
        len(parts) > 2
        and parts[:2] == SNAPSHOT_PARTS
        and ".." not in parts
        and "." not in raw_parts
        and "" not in raw_parts
    )


def read_diff(source: str) -> str | None:
    try:
        raw = sys.stdin.buffer.read() if source == "-" else Path(source).read_bytes()
        return raw.decode("utf-8")
    except FileNotFoundError:
        print(f"missing file: {source}", file=sys.stderr)
        return None
    except OSError, UnicodeDecodeError:
        print(f"unreadable input: {source}", file=sys.stderr)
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
