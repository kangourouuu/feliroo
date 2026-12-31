import importlib.util
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any


def _load(name: str, filename: str) -> Any:
    spec: Any = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_rules = _load("snapshot_output_rules", "snapshot-output-rules.py")
_store = _rules._store
STATUS_KEYS: tuple[str, ...] = _store.STATUS_KEYS
build_status = _rules.build_status


def check_output_dir(output: Path, snapshots: Path | None) -> str | None:
    if snapshots is not None:
        resolved_out = output.resolve()
        resolved_snap = snapshots.resolve()
        if resolved_out == resolved_snap:
            return "output directory equals snapshots directory"
        if resolved_out.is_relative_to(resolved_snap):
            return "output directory is inside snapshots directory"
    if output.exists() or output.is_symlink():
        if not output.is_dir():
            return "output path exists and is not a directory"
        if any(output.iterdir()):
            return "output directory is not empty"
    return None


def _publish_one(
    output: Path,
    snapshots: Path,
    source: Mapping[str, Any],
    outcome: Any,
    old_entries: dict[str, dict[str, Any]],
    day: str,
) -> Any:
    sid = str(source["id"])
    target, old_file = output / f"{sid}.md", snapshots / f"{sid}.md"
    action, update_meta, next_outcome = _rules.publish_decision(
        source, outcome, old_file, has_old_entry=sid in old_entries
    )
    if action == "write":
        origin = str(getattr(outcome, "origin", None) or "live")
        captured = _rules._date_str(getattr(outcome, "captured_on", None)) or day
        ecfr = None if origin == "archive" else getattr(outcome, "ecfr_date", None)
        _store.write_snapshot(
            target,
            sid,
            origin,
            captured,
            str(source["url"]),
            str(outcome.fetched_url),
            str(outcome.text),
            ecfr,
        )
    elif action == "copy":
        _store.copy_snapshot(old_file, target)
        if update_meta:
            _rules._set_old_meta(old_entries, sid, old_file)
    return next_outcome


def write_output(
    output: Path,
    snapshots: Path,
    sources: Sequence[Mapping[str, Any]],
    outcomes: Mapping[str, Any] | Sequence[Any],
    run_date: date,
) -> None:
    indexed = _rules._index_outcomes(outcomes)
    old_entries = _rules._read_old_status(snapshots / "status.json")
    day = run_date.isoformat()
    published: dict[str, Any] = {}
    for source in _rules._official_sorted(sources):
        sid = str(source["id"])
        published[sid] = _publish_one(output, snapshots, source, indexed[sid], old_entries, day)
    entries = build_status(sources, published, old_entries, run_date)
    _store.atomic_write_text(
        output / "status.json",
        json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
    )
