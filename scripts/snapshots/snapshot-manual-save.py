import importlib.util
import os
import re
import stat
import sys
import zoneinfo
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _load(name: str, filename: str) -> Any:
    if name in sys.modules:
        if sys.modules[name] is None:
            raise ModuleNotFoundError(name)
        return sys.modules[name]
    spec: Any = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    sys.modules[name] = (mod := importlib.util.module_from_spec(spec))
    spec.loader.exec_module(mod)
    return mod


_extractors, _checks, _run = (
    _load(f"snapshot_{k}", f"snapshot-{k}.py") for k in ("extractors", "checks", "run")
)


class ManualSaveError(ValueError):
    pass


@dataclass(frozen=True)
class ManualEntry:
    source_id: str
    path: Path
    saved_on: date


def los_angeles_today(now: Callable[[], datetime] | None = None) -> date:
    dt = datetime.now(UTC) if now is None else now()
    return dt.astimezone(zoneinfo.ZoneInfo("America/Los_Angeles")).date()


def _source_map(sources: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(s["id"]): s for s in sources}


def _check_official_id(sid: str, by_id: Mapping[str, Mapping[str, Any]], seen: set[str]) -> str:
    if not sid.strip():
        raise ManualSaveError("missing source id")
    if sid not in by_id:
        raise ManualSaveError(f"{sid}: unknown source id")
    if by_id[sid].get("official", True) is False:
        raise ManualSaveError(f"{sid}: source is not official")
    if sid in seen:
        raise ManualSaveError(f"{sid}: duplicate source id")
    seen.add(sid)
    return sid


def validate_official_ids(ids: Sequence[str], sources: Sequence[Mapping[str, Any]]) -> list[str]:
    by_id, seen = _source_map(sources), set[str]()
    return [_check_official_id(str(sid), by_id, seen) for sid in ids]


def validate_accept_shrink_ids(
    ids: Sequence[str], sources: Sequence[Mapping[str, Any]]
) -> frozenset[str]:
    return frozenset(validate_official_ids(ids, sources))


def _validate_path(sid: str, raw_path: str) -> Path:
    if not raw_path.strip():
        raise ManualSaveError(f"{sid}: missing file path")
    path = Path(raw_path)
    try:
        st = path.stat()
    except FileNotFoundError:
        raise ManualSaveError(f"{sid}: file does not exist: {path}") from None
    except OSError as exc:
        raise ManualSaveError(f"{sid}: cannot access file {path}: {exc}") from None
    if stat.S_ISDIR(st.st_mode):
        raise ManualSaveError(f"{sid}: path is a directory: {path}")
    if not stat.S_ISREG(st.st_mode):
        raise ManualSaveError(f"{sid}: path is not a regular file: {path}")
    if not os.access(path, os.R_OK):
        raise ManualSaveError(f"{sid}: file is not readable: {path}")
    return path


def _validate_saved_on(sid: str, raw_date: str, run_date: date) -> date:
    if not raw_date.strip():
        raise ManualSaveError(f"{sid}: missing SAVED_ON date")
    try:
        saved_on = date.fromisoformat(raw_date) if DATE_RE.fullmatch(raw_date) else None
    except ValueError:
        saved_on = None
    if saved_on is None:
        raise ManualSaveError(f"{sid}: invalid SAVED_ON date {raw_date!r} (expected YYYY-MM-DD)")
    if saved_on > run_date:
        raise ManualSaveError(f"{sid}: SAVED_ON {raw_date} is after run date {run_date}")
    return saved_on


def validate_from_file_entries(
    entries: Sequence[Sequence[str]],
    sources: Sequence[Mapping[str, Any]],
    run_date: date | None = None,
) -> list[ManualEntry]:
    eff, by_id, seen = run_date or los_angeles_today(), _source_map(sources), set[str]()
    validated: list[ManualEntry] = []
    for entry in entries:
        if len(entry) != 3:
            raise ManualSaveError(f"invalid entry (expected ID PATH SAVED_ON): {entry!r}")
        sid = _check_official_id(str(entry[0]), by_id, seen)
        validated.append(
            ManualEntry(
                sid, _validate_path(sid, str(entry[1])), _validate_saved_on(sid, str(entry[2]), eff)
            )
        )
    return validated


def build_manual_outcome(
    entry: ManualEntry,
    source: Mapping[str, Any],
    old_text: str | None,
    run_date: date,
    *,
    accept_shrink: bool = False,
) -> Any:
    sid, res = entry.source_id, "kept" if old_text is not None else "no-file"
    try:
        text = _extractors.extract_by_bytes(entry.path.read_bytes())
        old = None if accept_shrink else old_text
        reason = _checks.check_text(text, old, str(source.get("must_contain", "")))
        if reason is None:
            return _run.SourceOutcome(
                sid, "saved", "", "manual", entry.saved_on, run_date, text, entry.path.name, None
            )
    except _extractors.TitleRejected as fail:
        reason = str(fail)
    except Exception as exc:  # noqa: BLE001
        reason = f"error: {type(exc).__name__}: {exc}"
    return _run.SourceOutcome(sid, res, reason, None, None, run_date, None, None)


def build_manual_outcomes(
    entries: Sequence[ManualEntry],
    sources: Sequence[Mapping[str, Any]],
    old_texts: Mapping[str, str | None],
    run_date: date | None = None,
    *,
    accept_shrink_ids: Collection[str] = (),
) -> list[Any]:
    eff, by_id = run_date or los_angeles_today(), _source_map(sources)
    return [
        build_manual_outcome(
            e,
            by_id[e.source_id],
            old_texts.get(e.source_id),
            eff,
            accept_shrink=e.source_id in accept_shrink_ids,
        )
        for e in entries
    ]


def collect_from_file(
    raw_entries: Sequence[Sequence[str]],
    sources: Sequence[Mapping[str, Any]],
    official: Sequence[Mapping[str, Any]],
    read_old_text: Callable[[str], str | None],
    run_date: date,
    *,
    accept_shrink_ids: Collection[str] = (),
) -> list[Any]:
    entries = validate_from_file_entries(raw_entries, sources, run_date)
    old_texts = {e.source_id: read_old_text(e.source_id) for e in entries}
    built = build_manual_outcomes(
        entries, official, old_texts, run_date, accept_shrink_ids=accept_shrink_ids
    )
    by_id = {o.source_id: o for o in built}
    return [
        by_id.get(
            str(s["id"]),
            _run.SourceOutcome(
                str(s["id"]), "skipped", "not in this run", None, None, run_date, None, None
            ),
        )
        for s in official
    ]
