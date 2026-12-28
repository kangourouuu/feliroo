import argparse
import os
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = REPO_ROOT / ".agents" / "skills"
DEFAULT_TARGET = REPO_ROOT / ".claude" / "skills"


def collect_entries(root):
    if root.is_symlink() or not root.exists():
        return set(), set(), set()
    if not root.is_dir():
        return set(), set(), set()
    files, dirs, links = set(), set(), set()
    stack = [root]
    while stack:
        current = stack.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                path = Path(entry.path)
                rel = path.relative_to(root)
                if entry.is_symlink():
                    links.add(rel)
                elif entry.is_dir(follow_symlinks=False):
                    dirs.add(rel)
                    stack.append(path)
                else:
                    files.add(rel)
    return files, dirs, links


def ancestor_stop(source, target):
    if source.is_relative_to(REPO_ROOT) and target.is_relative_to(REPO_ROOT):
        return REPO_ROOT
    return Path(os.path.commonpath([source, target]))


def find_symlink_ancestor(path, stop_at):
    current = path
    while current != stop_at and current != current.parent:
        if current.is_symlink():
            return current
        current = current.parent
    return None


def validate_roots(source, target):
    source = Path(os.path.abspath(source))
    target = Path(os.path.abspath(target))
    stop_at = ancestor_stop(source, target)
    linked_source = find_symlink_ancestor(source, stop_at)
    if linked_source is not None:
        return f"Refusing symlinked source path: {linked_source}"
    if not source.is_dir():
        return f"Source directory not found: {source}"
    linked_target = find_symlink_ancestor(target, stop_at)
    if linked_target is not None:
        return f"Refusing symlinked target path: {linked_target}"
    _, _, source_links = collect_entries(source)
    if source_links:
        joined = ", ".join(sorted(rel.as_posix() for rel in source_links))
        return f"Refusing symlinked source entries: {joined}"
    return None


def find_differences(source, target):
    source_files, source_dirs, _ = collect_entries(source)
    target_files, target_dirs, target_links = collect_entries(target)
    diffs = {rel.as_posix() for rel in target_links}

    for rel in source_files | target_files:
        if (
            rel not in source_files
            or rel not in target_files
            or (source / rel).read_bytes() != (target / rel).read_bytes()
        ):
            diffs.add(rel.as_posix())

    for rel in (source_dirs - target_dirs) | (target_dirs - source_dirs):
        prefix = f"{rel.as_posix()}/"
        if not any(item.startswith(prefix) for item in diffs):
            diffs.add(rel.as_posix())

    return sorted(diffs)


def sync_directory(source, target):
    if target.exists() and not target.is_dir():
        target.unlink()
    target.mkdir(parents=True, exist_ok=True)

    source_files, source_dirs, _ = collect_entries(source)
    target_files, target_dirs, target_links = collect_entries(target)

    for rel in target_links:
        (target / rel).unlink()

    for rel in target_files - source_files:
        (target / rel).unlink()

    stale_dirs = sorted(target_dirs - source_dirs, key=lambda p: len(p.parts), reverse=True)
    for rel in stale_dirs:
        path = target / rel
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)

    for rel in sorted(source_dirs):
        (target / rel).mkdir(parents=True, exist_ok=True)

    for rel in sorted(source_files):
        destination = target / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / rel, destination)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Mirror .agents/skills into .claude/skills.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit 1 and print differing paths when target differs from source.",
    )
    return parser.parse_args(argv)


def main(argv=None, source=None, target=None):
    args = parse_args(argv)
    source_dir = Path(source) if source is not None else DEFAULT_SOURCE
    target_dir = Path(target) if target is not None else DEFAULT_TARGET

    error = validate_roots(source_dir, target_dir)
    if error:
        print(error, file=sys.stderr)
        return 1

    if args.check:
        diffs = find_differences(source_dir, target_dir)
        if diffs:
            print("\n".join(diffs))
            return 1
        return 0

    sync_directory(source_dir, target_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
