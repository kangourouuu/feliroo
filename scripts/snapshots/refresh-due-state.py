import argparse
import runpy
import sys
import zoneinfo
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

DEFAULT_STATE_PATH = Path("/var/lib/feliroo/last-publish-date")
VIETNAM_TZ = "Asia/Ho_Chi_Minh"
CADENCE_DAYS = 3


def vietnam_today(now: Callable[[], datetime] | None = None) -> date:
    dt = datetime.now(UTC) if now is None else now()
    return dt.astimezone(zoneinfo.ZoneInfo(VIETNAM_TZ)).date()


def read_last_publish_date(state_path: Path = DEFAULT_STATE_PATH) -> date | None:
    if state_path.is_symlink():
        raise ValueError(f"state file must not be a symlink: {state_path}")
    try:
        raw = state_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ValueError(f"cannot read state file {state_path}: {error}") from error
    if len(raw) != 10:
        raise ValueError(f"invalid publish date in {state_path}: {raw!r}")
    return date.fromisoformat(raw)


def is_publish_due(
    state_path: Path = DEFAULT_STATE_PATH, now: Callable[[], datetime] | None = None
) -> tuple[bool, date, date | None]:
    today = vietnam_today(now)
    last = read_last_publish_date(state_path)
    return last is None or (today - last).days >= CADENCE_DAYS, today, last


def record_publish_date(
    state_path: Path = DEFAULT_STATE_PATH, now: Callable[[], datetime] | None = None
) -> date:
    if state_path.is_symlink():
        raise ValueError(f"state file must not be a symlink: {state_path}")
    today = vietnam_today(now)
    store = runpy.run_path(str(Path(__file__).with_name("snapshot-store.py")))
    store["atomic_write_text"](state_path, f"{today.isoformat()}\n")
    return today


def main(
    argv: Sequence[str] | None = None,
    *,
    state_path: Path = DEFAULT_STATE_PATH,
    now: Callable[[], datetime] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="Check or update snapshot publish cadence state.")
    parser.add_argument("--state-file", type=Path, default=None)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args(argv)
    target = args.state_file or state_path
    try:
        if args.record:
            print(f"recorded: {record_publish_date(target, now=now).isoformat()}")
            return 0
        due, today, last = is_publish_due(target, now=now)
    except (OSError, ValueError, zoneinfo.ZoneInfoNotFoundError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    last_text = "none" if last is None else last.isoformat()
    if not due:
        print(f"not due: last={last_text} today={today.isoformat()}")
        return 1
    print(f"due: last={last_text} today={today.isoformat()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
