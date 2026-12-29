import re
from pathlib import Path, PurePosixPath

ALLOWED_IGNORED_NAMES = {
    "__pycache__",
    ".DS_Store",
    "node_modules",
    ".next",
    ".coverage",
    ".ruff_cache",
}
SAVED_AGENT_RUN_FILES = re.compile(r"\.agent-runs/(dispatch\.json|report(-[A-Za-z0-9_-]+)?\.md)")
AGENT_RUN_FILES = re.compile(r"\.agent-runs/(?!run-log\.jsonl\Z).+")


def default_archive_root(pr: int) -> Path:
    return Path(f"/tmp/feliroo-pr{pr}-cleanup-artifacts/notes")  # nosec B108


def read_note(wt: Path, name: str, stop_error: type[Exception]) -> tuple[tuple[str, ...], bytes]:
    rel = name.removeprefix(".agent-runs/")
    parts = PurePosixPath(rel).parts
    if not name.startswith(".agent-runs/") or any(p in {"", ".", ".."} for p in rel.split("/")):
        raise stop_error(f"invalid note path: {name}")
    if (cur := wt / ".agent-runs").is_symlink():
        raise stop_error(f"refusing symlink note directory: {cur}")
    for part in parts:
        if (cur := cur / part).is_symlink():
            raise stop_error(f"refusing symlink note: {cur}")
    if not cur.is_file():
        raise stop_error(f"unreadable note file: {cur}")
    return parts, cur.read_bytes()


def preserve_notes(
    notes: dict[str, list[str]],
    pr: int,
    stop_error: type[Exception],
    archive_root: Path | None = None,
) -> list[Path]:
    root = archive_root if archive_root is not None else default_archive_root(pr)
    if root.is_symlink():
        raise stop_error(f"refusing symlink archive root: {root}")
    planned: dict[Path, bytes] = {}
    dirs: set[Path] = set()
    for wt_path, names in notes.items():
        for name in names:
            parts, data = read_note(Path(wt_path), name, stop_error)
            cur, ancestors = root, []
            for part in parts[:-1]:
                if (cur := cur / part).is_symlink() or (cur.exists() and not cur.is_dir()):
                    raise stop_error(f"invalid archive directory: {cur}")
                ancestors.append(cur)
            dest = cur / parts[-1]
            if dest.is_symlink() or (dest.exists() and not dest.is_file()):
                raise stop_error(f"invalid archive destination: {dest}")
            if dest.exists() and dest.read_bytes() != data:
                raise stop_error(f"archive conflict at {dest}: existing file differs")
            if dest in dirs or any(a in planned for a in ancestors):
                raise stop_error(f"archive conflict at {dest}: path is both file and directory")
            if dest in planned and planned[dest] != data:
                raise stop_error(f"archive conflict at {dest}: different note contents")
            planned[dest] = data
            dirs.update(ancestors)
    for dest, data in planned.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            dest.write_bytes(data)
    return list(planned)


def apply_notes(
    notes: dict[str, list[str]], pr: int, stop_error: type[Exception], archive_root: Path | None
) -> None:
    for dest in preserve_notes(notes, pr, stop_error, archive_root):
        print(f"preserved: {dest}")
