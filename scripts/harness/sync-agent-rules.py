import argparse
import json
import os
import runpy
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = REPO_ROOT / ".agents" / "rules"
DEFAULT_TARGET = REPO_ROOT / ".claude" / "rules"
ALLOWED_KEYS = ("trigger", "globs")
safety = runpy.run_path(str(Path(__file__).with_name("sync-agent-rules-safety.py")))
require_unlinked_paths = safety["require_unlinked_paths"]
read_rule_text = safety["read_rule_text"]


class RuleParseError(ValueError):
    pass


def strip_matching_quotes(text: str, filename: str) -> str:
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        inner = text[1:-1]
        if text[0] in inner:
            raise RuleParseError(f"{filename}: invalid quotes in glob {text!r}")
        return inner.strip()
    if any(quote in text for quote in ("'", '"')):
        raise RuleParseError(f"{filename}: unmatched quote in glob {text!r}")
    return text


def parse_globs(raw: str, filename: str) -> list[str]:
    text = raw.strip()
    if not text:
        raise RuleParseError(f"{filename}: globs must not be empty")
    if (
        len(text) >= 2
        and text[0] == text[-1]
        and text[0] in ("'", '"')
        and text[0] not in text[1:-1]
    ):
        text = text[1:-1]
    patterns: list[str] = []
    for part in text.split(","):
        item = strip_matching_quotes(part.strip(), filename)
        if not item:
            raise RuleParseError(f"{filename}: empty glob pattern")
        patterns.append(item)
    return patterns


def parse_rule(text: str, filename: str) -> tuple[list[str], str]:
    lines = text.splitlines(keepends=True)
    if len(lines) < 3 or lines[0].rstrip("\r\n") != "---":
        raise RuleParseError(f"{filename}: missing opening frontmatter delimiter")
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip("\r\n") == "---"), None)
    if end is None:
        raise RuleParseError(f"{filename}: missing closing frontmatter delimiter")
    fields: dict[str, str] = {}
    for raw_line in lines[1:end]:
        line = raw_line.rstrip("\r\n")
        if ":" not in line:
            raise RuleParseError(f"{filename}: invalid frontmatter line {line!r}")
        key, value = line.split(":", 1)
        key = key.strip()
        if key not in ALLOWED_KEYS:
            raise RuleParseError(f"{filename}: unsupported frontmatter key {key!r}")
        if key in fields:
            raise RuleParseError(f"{filename}: duplicate frontmatter key {key!r}")
        fields[key] = value.strip()
    if fields.get("trigger") != "glob":
        raise RuleParseError(f"{filename}: trigger must be 'glob', got {fields.get('trigger')!r}")
    if "globs" not in fields:
        raise RuleParseError(f"{filename}: missing required key 'globs'")
    return parse_globs(fields["globs"], filename), "".join(lines[end + 1 :])


def render_claude_rule(patterns: list[str], import_path: str) -> bytes:
    items = "\n".join(f"  - {json.dumps(pattern)}" for pattern in patterns)
    return f"---\npaths:\n{items}\n---\n\n@{import_path}\n".encode()


def collect_expected_rules(source_dir: Path, target_dir: Path) -> dict[str, bytes]:
    if not source_dir.is_dir():
        raise RuleParseError(f"{source_dir}: source rules directory not found")
    expected: dict[str, bytes] = {}
    resolved_target = target_dir.resolve()
    for entry in sorted(source_dir.iterdir(), key=lambda path: path.name):
        if entry.is_dir(follow_symlinks=False) or not entry.name.endswith(".md"):
            continue
        if entry.is_symlink():
            raise RuleParseError(f"{entry.name}: symlinked rule file is not allowed")
        patterns, _ = parse_rule(read_rule_text(entry), entry.name)
        import_path = Path(os.path.relpath(entry.resolve(), resolved_target)).as_posix()
        expected[entry.name] = render_claude_rule(patterns, import_path)
    return expected


def extract_import_paths(text: str) -> list[str]:
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            start = end + 1
    return [line.strip()[1:].strip() for line in lines[start:] if line.strip().startswith("@")]


def find_missing_imports(target_dir: Path) -> list[str]:
    if not target_dir.exists():
        return []
    missing: list[str] = []
    for entry in sorted(target_dir.iterdir(), key=lambda path: path.name):
        if not entry.is_file(follow_symlinks=False):
            continue
        text = entry.read_bytes().decode("utf-8", errors="replace")
        for import_path in extract_import_paths(text):
            if not (entry.parent / import_path).is_file():
                missing.append(f"{entry.name}: missing import {import_path}")
    return missing


def find_differences(expected: dict[str, bytes], target_dir: Path) -> list[str]:
    if not target_dir.exists():
        return sorted(expected)
    seen = {entry.name: entry for entry in target_dir.iterdir()}
    diffs = [
        name
        for name, entry in seen.items()
        if name not in expected
        or not entry.is_file(follow_symlinks=False)
        or entry.read_bytes() != expected[name]
    ]
    diffs.extend(name for name in expected if name not in seen)
    return sorted(diffs)


def write_atomic(dest: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, dest)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def sync_rules(expected: dict[str, bytes], target_dir: Path) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)
    for name, data in sorted(expected.items()):
        write_atomic(target_dir / name, data)
    for entry in sorted(target_dir.iterdir(), key=lambda path: path.name):
        if entry.name not in expected and (
            entry.is_symlink() or entry.is_file(follow_symlinks=False)
        ):
            entry.unlink()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate .claude/rules stubs from .agents/rules.")
    parser.add_argument("--check", action="store_true", help="Exit 1 when stubs differ.")
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    source: Path | None = None,
    target: Path | None = None,
) -> int:
    args = parse_args(argv)
    source_dir = Path(source) if source is not None else DEFAULT_SOURCE
    target_dir = Path(target) if target is not None else DEFAULT_TARGET
    problems: list[str] = []
    try:
        require_unlinked_paths(source_dir, target_dir)
        if target_dir.exists() and not target_dir.is_dir():
            raise RuleParseError(f"{target_dir}: target rules path must be a directory")
        expected = collect_expected_rules(source_dir, target_dir)
        if args.check:
            problems = find_differences(expected, target_dir) + find_missing_imports(target_dir)
        else:
            sync_rules(expected, target_dir)
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    if problems:
        print("\n".join(problems))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
