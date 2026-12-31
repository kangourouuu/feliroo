import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

BRANCH_PREFIX, VIETNAM_TZ = "chore/snapshots-", ZoneInfo("Asia/Ho_Chi_Minh")
BRANCH_RE = re.compile(rf"{re.escape(BRANCH_PREFIX)}(\d{{4}}-\d{{2}}-\d{{2}})")
DateArg = date | datetime | str | None


def parse_branch_date(branch: str) -> date:
    if not isinstance(branch, str) or not (m := BRANCH_RE.fullmatch(branch)):
        raise ValueError(f"invalid snapshot branch: {branch!r}")
    return date.fromisoformat(m.group(1))


def is_valid_branch_name(branch: str) -> bool:
    try:
        return bool(parse_branch_date(branch))
    except ValueError:
        return False


def branch_name(run_date: DateArg = None) -> str:
    d = datetime.now(VIETNAM_TZ).date() if run_date is None else run_date
    d = d.astimezone(VIETNAM_TZ).date() if isinstance(d, datetime) else d
    parse_branch_date(candidate := f"{BRANCH_PREFIX}{d}")
    return candidate


def resolve_branch(
    branch: str | None = None, run_date: DateArg = None, error_cls: type[Exception] = ValueError
) -> str:
    try:
        target = branch_name(run_date) if branch is None else branch.removeprefix("refs/heads/")
        parse_branch_date(target)
        return target
    except ValueError as error:
        raise error_cls(str(error)) from error
