import importlib.util
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any


def _load(name: str, filename: str) -> Any:
    spec: Any = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_store = _load("snapshot_store", "snapshot-store.py")
STATUS_KEYS: tuple[str, ...] = _store.STATUS_KEYS


def _date_str(value: Any) -> str | None:
    if isinstance(value, date):
        return value.isoformat()
    return None if value is None else str(value)


def _row(
    origin: str | None,
    captured_on: str | None,
    last_checked: str,
    result: str,
    reason: str,
) -> dict[str, Any]:
    return dict(zip(STATUS_KEYS, (origin, captured_on, last_checked, result, reason), strict=True))


def _index_outcomes(outcomes: Mapping[str, Any] | Sequence[Any]) -> dict[str, Any]:
    if isinstance(outcomes, Mapping):
        return dict(outcomes)
    return {str(outcome.source_id): outcome for outcome in outcomes}


def _official_sorted(sources: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    official = [s for s in sources if s.get("official", True) is not False]
    return sorted(official, key=lambda source: str(source["id"]))


def _read_old_status(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if type(data) is not dict:
        raise ValueError(f"invalid status file {path}")
    return dict(data)


def _read_old_meta(path: Path) -> dict[str, Any] | None:
    try:
        meta, _ = _store.read_snapshot(path)
    except _store.SNAPSHOT_READ_ERRORS:
        return None
    return {"origin": meta.get("origin"), "captured_on": _date_str(meta.get("captured_on"))}


def _set_old_meta(old_entries: dict[str, dict[str, Any]], sid: str, old_file: Path) -> None:
    meta = _read_old_meta(old_file)
    if meta is not None:
        old_entries[sid] = meta


def _entry_for(sid: str, outcome: Any, old: Mapping[str, Any] | None, day: str) -> dict[str, Any]:
    result = str(outcome.result)
    if result == "saved":
        saved_origin = str(getattr(outcome, "origin", None) or "live")
        saved_captured = _date_str(getattr(outcome, "captured_on", None)) or day
        return _row(saved_origin, saved_captured, day, "saved", "")
    if result == "no-file":
        return _row(None, None, day, "no-file", str(outcome.reason))
    if result == "skipped" and old is not None and all(key in old for key in STATUS_KEYS):
        return {key: old[key] for key in STATUS_KEYS}
    if result in ("kept", "unchanged", "skipped"):
        origin = old.get("origin") if old is not None else None
        captured = _date_str(old.get("captured_on")) if old is not None else None
        return _row(origin, captured, day, result, str(outcome.reason))
    raise ValueError(f"{sid}: unknown outcome result {result!r}")


def build_status(
    sources: Sequence[Mapping[str, Any]],
    outcomes: Mapping[str, Any] | Sequence[Any],
    old_entries: Mapping[str, Mapping[str, Any]],
    run_date: date,
) -> dict[str, dict[str, Any]]:
    indexed = _index_outcomes(outcomes)
    day = run_date.isoformat()
    entries: dict[str, dict[str, Any]] = {}
    for source in _official_sorted(sources):
        sid = str(source["id"])
        entries[sid] = _entry_for(sid, indexed[sid], old_entries.get(sid), day)
    return entries


def publish_decision(
    source: Mapping[str, Any],
    outcome: Any,
    old_file: Path,
    *,
    has_old_entry: bool,
) -> tuple[str, bool, Any]:
    sid, result = str(source["id"]), str(outcome.result)
    if result == "saved":
        if outcome.text is None or outcome.fetched_url is None:
            raise ValueError(f"{sid}: saved outcome requires text and fetched_url")
        new_origin = str(getattr(outcome, "origin", None) or "live")
        if new_origin == "manual":
            return "write", False, outcome
        old_meta = _read_old_meta(old_file) if old_file.is_file() else None
        old_origin = old_meta.get("origin") if old_meta is not None else None
        if new_origin == "archive":
            if old_origin in ("live", "manual"):
                why = str(getattr(outcome, "live_reason", None) or "archive copy not used")
                return "copy", True, SimpleNamespace(source_id=sid, result="kept", reason=why)
            return "write", False, outcome
        if old_origin == "manual" and not getattr(outcome, "replace_manual", False):
            next_out = SimpleNamespace(source_id=sid, result="kept", reason="manual file kept")
            return "copy", True, next_out
        url, fetched = str(source["url"]), str(outcome.fetched_url)
        text, ecfr = str(outcome.text), getattr(outcome, "ecfr_date", None)
        if _store.unchanged_meta(old_file, url, fetched, ecfr, text) is None:
            return "write", False, outcome
        next_out = SimpleNamespace(source_id=sid, result="unchanged", reason=str(outcome.reason))
        return "copy", True, next_out
    if result == "skipped" and old_file.is_file():
        return "copy", not has_old_entry, outcome
    if result in ("kept", "no-file") and old_file.is_file():
        next_out = SimpleNamespace(source_id=sid, result="kept", reason=str(outcome.reason))
        return "copy", True, next_out
    return "none", False, outcome
