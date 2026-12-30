import argparse
import importlib
import importlib.util
import sys
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

DEFAULT_SOURCES_PATH = Path(__file__).resolve().parents[2] / "data" / "sources.yaml"
REQUIRED_PACKAGES = ("yaml", "markdownify", "bs4", "pdfplumber")


def _dir_path(value: str) -> Path:
    if not value.strip():
        raise argparse.ArgumentTypeError("directory path must not be empty")
    return Path(value)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Fetch official snapshot pages.")
    p.add_argument("--snapshots-dir", type=_dir_path, default=None)
    p.add_argument("--output-dir", type=_dir_path, default=None)
    p.add_argument("--sources-file", type=Path, default=None)
    p.add_argument("--check-only", action="store_true")
    p.add_argument(
        "--from-file", action="append", nargs=3, default=[], metavar=("ID", "PATH", "SAVED_ON")
    )
    p.add_argument("--accept-shrink", action="extend", nargs="+", default=[], metavar="ID")
    p.add_argument("--retry-manual", action="extend", nargs="+", default=[], metavar="ID")
    args = p.parse_args(argv)
    if args.check_only:
        if args.output_dir is not None:
            p.error("--output-dir cannot be used with --check-only")
        if args.from_file:
            p.error("--from-file cannot be used with --check-only")
        if args.accept_shrink:
            p.error("--accept-shrink cannot be used with --check-only")
        if args.retry_manual:
            p.error("--retry-manual cannot be used with --check-only")
    elif args.snapshots_dir is None or args.output_dir is None:
        p.error("--snapshots-dir and --output-dir are required")
    if args.from_file and args.retry_manual:
        p.error("--retry-manual cannot be used with --from-file")
    if args.snapshots_dir is not None and not args.snapshots_dir.is_dir():
        p.error(f"snapshots directory does not exist: {args.snapshots_dir}")
    return args


def _load(name: str, filename: str) -> Any:
    if name in sys.modules:
        if sys.modules[name] is None:
            raise ModuleNotFoundError(name)
        return sys.modules[name]
    spec: Any = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _old_state(store: Any, snaps: Path | None, sid: str) -> tuple[str | None, str | None]:
    if snaps is None or not (path := snaps / f"{sid}.md").is_file():
        return None, None
    try:
        meta, body = store.read_snapshot(path)
    except store.SNAPSHOT_READ_ERRORS:
        return None, None
    return (str(o) if (o := meta.get("origin")) is not None else None), body


def _skip(
    src: Mapping[str, Any], origin: str | None, retry_manual_ids: Collection[str] = ()
) -> str | None:
    if retry_manual_ids:
        return None if str(src["id"]) in retry_manual_ids else "not in this run"
    if src.get("refresh") == "manual":
        return "refresh: manual"
    return "origin: manual" if origin == "manual" else None


def _collect(
    official: Sequence[Mapping[str, Any]],
    sess: Any,
    mods: tuple[Any, ...],
    snaps: Path | None,
    day: date,
    accept_shrink_ids: Collection[str] = (),
    retry_manual_ids: Collection[str] = (),
) -> list[Any]:
    req_m, run_m, store_m = mods
    prep = [(s, *_old_state(store_m, snaps, str(s["id"]))) for s in official]
    need_t = any(
        _skip(s, o, retry_manual_ids) is None
        and str(s.get("fetch_url") or s["url"]).startswith(req_m.ECFR_API_PREFIX)
        for s, o, _ in prep
    )
    titles, err = req_m.fetch_ecfr_titles(sess) if need_t else (None, None)
    out: list[Any] = []
    for s, o, old in prep:
        if (why := _skip(s, o, retry_manual_ids)) is not None:
            out.append(
                run_m.SourceOutcome(str(s["id"]), "skipped", why, None, None, day, None, None)
            )
        else:
            out.append(
                run_m.fetch_source_outcome(
                    sess,
                    s,
                    titles,
                    err,
                    old,
                    day,
                    accept_shrink_ids=accept_shrink_ids,
                    retry_manual_ids=retry_manual_ids,
                )
            )
    return out


def _report_check_only(outcomes: Sequence[Any]) -> int:
    for outcome in outcomes:
        suffix = f" ({outcome.reason})" if outcome.reason else ""
        print(f"{outcome.source_id}: {outcome.result}{suffix}")
    return 1 if any(o.phrase_failed for o in outcomes) else 0


def main(
    argv: Sequence[str] | None = None,
    *,
    sources_path: Path = DEFAULT_SOURCES_PATH,
    opener: Any | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] | None = None,
) -> int:
    args = parse_args(argv)
    try:
        for pkg in REQUIRED_PACKAGES:
            importlib.import_module(pkg)
        mods = ("sources", "requests", "run", "output", "store", "manual-save")
        src_m, req_m, run_m, out_m, store_m, man_m = (
            _load(f"snapshot_{k.replace('-', '_')}", f"snapshot-{k}.py") for k in mods
        )
        prob = (
            None if args.check_only else out_m.check_output_dir(args.output_dir, args.snapshots_dir)
        )
        if prob:
            print(prob, file=sys.stderr)
            return 2
        sources = src_m.load_sources(args.sources_file or sources_path)
        day, off = man_m.los_angeles_today(now), src_m.official_sources(sources)
        try:
            shrink_ids = man_m.validate_accept_shrink_ids(args.accept_shrink, sources)
            retry_ids = frozenset(man_m.validate_official_ids(args.retry_manual, sources))
            if args.from_file:
                outcomes = man_m.collect_from_file(
                    args.from_file,
                    sources,
                    off,
                    lambda sid: _old_state(store_m, args.snapshots_dir, sid)[1],
                    day,
                    accept_shrink_ids=shrink_ids,
                )
        except man_m.ManualSaveError as exc:
            print(exc, file=sys.stderr)
            return 2
        if not args.from_file:
            op = req_m.build_opener() if opener is None else opener
            sess = req_m.RequestSession(opener=op, clock=clock, sleep=sleep)
            outcomes = _collect(
                off,
                sess,
                (req_m, run_m, store_m),
                args.snapshots_dir,
                day,
                shrink_ids,
                retry_ids,
            )
        if args.check_only:
            return _report_check_only(outcomes)
        out_m.write_output(args.output_dir, args.snapshots_dir, sources, outcomes, day)
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
