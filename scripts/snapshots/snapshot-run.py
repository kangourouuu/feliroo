import importlib.util
import sys
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any


def _load(name: str, filename: str) -> Any:
    spec: Any = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_requests = _load("snapshot_requests", "snapshot-requests.py")
_extractors = _load("snapshot_extractors", "snapshot-extractors.py")
_checks = _load("snapshot_checks", "snapshot-checks.py")
_archive = _load("snapshot_archive", "snapshot-archive.py")


class _FetchFailure(Exception):
    pass


@dataclass(frozen=True)
class SourceOutcome:
    source_id: str
    result: str
    reason: str
    origin: str | None
    captured_on: date | None
    last_checked: date
    text: str | None
    fetched_url: str | None
    ecfr_date: str | None = None
    live_reason: str | None = None
    phrase_failed: bool = False
    replace_manual: bool = False


def _ok(res: Any) -> tuple[bytes, str]:
    if res.error:
        raise _FetchFailure(str(res.error))
    if res.status != 200:
        raise _FetchFailure(f"HTTP {res.status}")
    return bytes(res.body), str(res.url)


def _resolve(url: str, titles: Mapping[int, str] | None, err: str | None) -> tuple[str, str | None]:
    if not url.startswith(_requests.ECFR_API_PREFIX):
        return url, None
    if titles is None:
        raise _FetchFailure(err or "eCFR titles unavailable")
    try:
        return _requests.resolve_ecfr_url(url, titles)
    except KeyError as missing:
        raise _FetchFailure(f"missing eCFR title {missing.args[0]}") from None


def _fail(sid: str, res: str, reason: str, day: date, *, phrase: bool = False) -> SourceOutcome:
    return SourceOutcome(sid, res, reason, None, None, day, None, None, phrase_failed=phrase)


def _attempt_live(
    session: Any,
    source: Mapping[str, Any],
    titles: Mapping[int, str] | None,
    titles_error: str | None,
    old_text: str | None,
    day: date,
    *,
    accept_shrink_ids: Collection[str] = (),
    replace_manual: bool = False,
) -> tuple[SourceOutcome | None, str, bool]:
    sid, res = str(source["id"]), "kept" if old_text is not None else "no-file"
    url_in = str(source.get("fetch_url") or source["url"])
    try:
        url, ecfr = _resolve(url_in, titles, titles_error)
        raw, req_url = _ok(session.fetch(url, source_id=sid))
        text, body_url = _extractors.extract_content(
            raw, url, lambda u: _ok(session.fetch(u, source_id=sid))
        )
        final = body_url if body_url != url else req_url
        old = None if sid in accept_shrink_ids else old_text
        problem = _checks.check_text(text, old, str(source.get("must_contain", "")))
        if problem is None:
            return (
                SourceOutcome(
                    sid,
                    "saved",
                    "",
                    "live",
                    day,
                    day,
                    text,
                    final,
                    ecfr,
                    replace_manual=replace_manual,
                ),
                "",
                False,
            )
        if problem == "shrink":
            return _fail(sid, res, "shrink", day), "", False
        return None, problem, problem == "must_contain"
    except (_FetchFailure, _extractors.TitleRejected) as fail:
        return None, str(fail), False
    except Exception as exc:  # noqa: BLE001
        return None, f"error: {type(exc).__name__}: {exc}", False


def _attempt_archive(
    session: Any,
    source: Mapping[str, Any],
    archive_copy: Any,
    old_text: str | None,
    day: date,
    live_reason: str,
    *,
    accept_shrink_ids: Collection[str] = (),
) -> SourceOutcome:
    sid, res = str(source["id"]), "kept" if old_text is not None else "no-file"
    try:
        try:
            arch_url = _archive.archive_url(str(source["url"]), archive_copy)
            raw, final_url = _ok(session.fetch(arch_url, source_id=sid))
            captured = _archive.capture_date(final_url, archive_copy)
        except ValueError as err:
            raise _FetchFailure(str(err)) from None
        text, _ = _extractors.extract_content(raw, arch_url)
        old = None if sid in accept_shrink_ids else old_text
        problem = _checks.check_text(text, old, str(source.get("must_contain", "")))
        if problem is not None:
            return _fail(sid, res, problem, day, phrase=problem == "must_contain")
        return SourceOutcome(
            sid, "saved", "", "archive", captured, day, text, final_url, live_reason=live_reason
        )
    except (_FetchFailure, _extractors.TitleRejected) as fail:
        reason = str(fail)
    except Exception as exc:  # noqa: BLE001
        reason = f"error: {type(exc).__name__}: {exc}"
    return _fail(sid, res, reason, day)


def fetch_source_outcome(
    session: Any,
    source: Mapping[str, Any],
    titles: Mapping[int, str] | None,
    titles_error: str | None,
    old_text: str | None,
    run_date: date,
    *,
    accept_shrink_ids: Collection[str] = (),
    retry_manual_ids: Collection[str] = (),
) -> SourceOutcome:
    sid, res = str(source["id"]), "kept" if old_text is not None else "no-file"
    if source.get("official", True) is False:
        return SourceOutcome(sid, "skipped", "not official", None, None, run_date, None, None)
    retry = sid in retry_manual_ids
    if source.get("refresh") == "manual" and not retry:
        return SourceOutcome(sid, "skipped", "refresh: manual", None, None, run_date, None, None)
    outcome, live_reason, phrase_failed = _attempt_live(
        session,
        source,
        titles,
        titles_error,
        old_text,
        run_date,
        accept_shrink_ids=accept_shrink_ids,
        replace_manual=retry,
    )
    if outcome is not None:
        return outcome
    archive_copy = source.get("archive_copy")
    if archive_copy is None or retry:
        return _fail(sid, res, live_reason, run_date, phrase=phrase_failed)
    return _attempt_archive(
        session,
        source,
        archive_copy,
        old_text,
        run_date,
        live_reason,
        accept_shrink_ids=accept_shrink_ids,
    )
