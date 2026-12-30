import json
import re
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

MISSING_RESULTS = frozenset({"skipped", "no-file"})
MISSING_HEADING_RE = re.compile(r"(?m)^ {0,3}## Missing snapshots\s*$")


def _read_regular_text(path: Path) -> str | None:
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return None
        return path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return None


def _read_status(status_path: Path) -> dict[str, Any]:
    raw = _read_regular_text(status_path)
    if raw is None:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _read_sources(sources_path: Path) -> dict[str, Mapping[str, Any]] | None:
    raw = _read_regular_text(sources_path)
    if raw is None:
        return None
    try:
        data = yaml.safe_load(raw)
    except ValueError, yaml.YAMLError:
        return None
    entries = data.get("sources") if isinstance(data, Mapping) else None
    if not isinstance(entries, list):
        return None
    return {e["id"]: e for e in entries if isinstance(e, Mapping) and isinstance(e.get("id"), str)}


def _snapshot_present(snapshots_dir: Path, sid: str) -> bool:
    try:
        (snapshots_dir / f"{sid}.md").lstat()
        return True
    except FileNotFoundError:
        return False


def _cell(value: Any) -> str:
    return "" if value is None else " ".join(str(value).split()).replace("|", "\\|")


def build_missing_table(worktree: Path) -> str:
    snapshots_dir = worktree / "data" / "snapshots"
    status = _read_status(snapshots_dir / "status.json")
    if not status:
        return ""
    sources = _read_sources(worktree / "data" / "sources.yaml")
    rows: list[tuple[str, Any, Any]] = []
    for sid in sorted(status):
        row = status[sid]
        if not isinstance(row, Mapping):
            continue
        if sources is not None:
            src = sources.get(sid)
            if src is None or src.get("official", True) is False:
                continue
        result = row.get("result")
        if not isinstance(result, str) or result not in MISSING_RESULTS:
            continue
        if _snapshot_present(snapshots_dir, sid):
            continue
        url = sources[sid].get("url") if sources is not None else None
        rows.append((sid, url if isinstance(url, str) else row.get("origin"), row.get("reason")))
    if not rows:
        return ""
    table = [
        "## Missing snapshots",
        "",
        "| Source | URL | Reason |",
        "| --- | --- | --- |",
        *(f"| {_cell(sid)} | {_cell(url)} | {_cell(reason)} |" for sid, url, reason in rows),
    ]
    return "\n".join(table)


def with_missing_section(pr_body: str, worktree: Path) -> str:
    if not pr_body.strip() or MISSING_HEADING_RE.search(pr_body):
        return pr_body
    missing = build_missing_table(worktree).strip()
    if not missing:
        return pr_body
    marker = "\n## Proof it works"
    if marker in pr_body:
        return pr_body.replace(marker, f"\n{missing}\n{marker}", 1)
    return f"{pr_body.rstrip()}\n\n{missing}\n"
