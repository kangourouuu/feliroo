import argparse
import importlib.util
import json
import stat
import subprocess  # nosec B404
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml

VALID_RESULTS = frozenset({"saved", "unchanged", "kept", "no-file", "skipped"})
Runner = Callable[[list[str], Path], subprocess.CompletedProcess[str]]


class SnapshotWriteError(Exception):
    pass


def _load(name: str, filename: str) -> Any:
    spec: Any = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_store = _load("snapshot_store", "snapshot-store.py")
_sources = _load("snapshot_sources", "snapshot-sources.py")


def _run_git(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)  # nosec B603


def _check_dir(folder: Path, label: str, *, must_exist: bool) -> None:
    if ".." in folder.parts:
        raise SnapshotWriteError(f"{label} contains parent path: {folder}")
    if folder.is_symlink():
        raise SnapshotWriteError(f"{label} is a symlink: {folder}")
    if not folder.exists():
        if must_exist:
            raise SnapshotWriteError(f"{label} does not exist: {folder}")
        return
    if not folder.is_dir():
        raise SnapshotWriteError(f"{label} is not a directory: {folder}")
    for entry in folder.iterdir():
        mode = entry.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise SnapshotWriteError(f"symlink in {label}: {entry.name}")
        if stat.S_ISDIR(mode):
            raise SnapshotWriteError(f"subfolder in {label}: {entry.name}")
        if not stat.S_ISREG(mode):
            raise SnapshotWriteError(f"non-regular file in {label}: {entry.name}")


def validate_source_id(raw_id: Any) -> str:
    if type(raw_id) is not str or not raw_id:
        raise SnapshotWriteError(f"invalid source id: {raw_id!r}")
    if raw_id in (".", "..") or "/" in raw_id or "\\" in raw_id or "\0" in raw_id:
        raise SnapshotWriteError(f"unsafe source id: {raw_id!r}")
    return raw_id


def _load_status(output_dir: Path, official_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    status_path = output_dir / "status.json"
    if not status_path.is_file():
        raise SnapshotWriteError(f"missing status.json in {output_dir}")
    data = json.loads(status_path.read_text(encoding="utf-8"))
    if type(data) is not dict:
        raise SnapshotWriteError("status.json must be a JSON object")
    for sid in official_ids:
        row = data.get(sid)
        if type(row) is not dict or set(row) != set(_store.STATUS_KEYS):
            raise SnapshotWriteError(f"invalid status row for {sid}")
        if type(row["result"]) is not str or row["result"] not in VALID_RESULTS:
            raise SnapshotWriteError(f"invalid status result for {sid}")
        md_exists = (output_dir / f"{sid}.md").is_file()
        if row["result"] in ("saved", "unchanged", "kept") and not md_exists:
            raise SnapshotWriteError(f"missing markdown file for {sid}")
        if row["result"] == "no-file" and md_exists:
            raise SnapshotWriteError(f"unexpected markdown file for {sid}")
    return data


def verify_tip(repo_dir: Path, recorded_tip: str, branch: str, runner: Runner) -> None:
    expected = recorded_tip.strip()
    if not expected:
        raise SnapshotWriteError("recorded tip must not be empty")
    ref = branch if branch.startswith("refs/") else f"refs/heads/{branch}"
    done = runner(["git", "ls-remote", "origin", ref], repo_dir)
    if done.returncode != 0:
        raise SnapshotWriteError(done.stderr.strip() or "git ls-remote failed")
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    if len(lines) != 1:
        raise SnapshotWriteError(f"missing or ambiguous origin ref: {ref}")
    sha, sep, found_ref = lines[0].partition("\t")
    if not sep or found_ref != ref or sha != expected:
        raise SnapshotWriteError(f"branch tip moved for {ref}: expected {expected}, got {sha}")


def publish_snapshots(
    output_dir: Path,
    snapshots_dir: Path,
    sources_file: Path,
    repo_dir: Path,
    recorded_tip: str,
    *,
    branch: str = "develop",
    runner: Runner = _run_git,
) -> None:
    _check_dir(output_dir, "output directory", must_exist=True)
    _check_dir(snapshots_dir, "snapshots directory", must_exist=False)
    if ".." in sources_file.parts:
        raise SnapshotWriteError(f"sources file contains parent path: {sources_file}")
    sources = _sources.load_sources(sources_file)
    for source in sources:
        if type(source) is not dict:
            raise SnapshotWriteError(f"invalid source entry: {source!r}")
        validate_source_id(source.get("id"))
    official_ids = sorted(str(s["id"]) for s in _sources.official_sources(sources))
    status_data = _load_status(output_dir, official_ids)
    verify_tip(repo_dir, recorded_tip, branch, runner)
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    written: set[str] = set()
    for sid in official_ids:
        src_md = output_dir / f"{sid}.md"
        if src_md.is_file():
            _store.copy_snapshot(src_md, snapshots_dir / f"{sid}.md")
            written.add(f"{sid}.md")
    for entry in list(snapshots_dir.iterdir()):
        if entry.name != "status.json" and entry.name not in written:
            entry.unlink()
    _store.write_status(snapshots_dir / "status.json", sources, status_data)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Write verified snapshot output into worktree.")
    for flag in ("--output-dir", "--snapshots-dir", "--sources-file", "--repo-dir"):
        p.add_argument(flag, type=Path, required=True)
    p.add_argument("--recorded-tip", required=True)
    p.add_argument("--branch", default="develop")
    return p.parse_args(argv)


def main(argv: Sequence[str] | None = None, *, runner: Runner = _run_git) -> int:
    args = parse_args(argv)
    try:
        publish_snapshots(
            args.output_dir,
            args.snapshots_dir,
            args.sources_file,
            args.repo_dir,
            args.recorded_tip,
            branch=args.branch,
            runner=runner,
        )
    except (SnapshotWriteError, OSError, ValueError, yaml.YAMLError) as exc:
        print(f"refresh-write-snapshots: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
