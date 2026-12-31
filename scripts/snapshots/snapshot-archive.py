import re
from datetime import date, datetime
from urllib.parse import urlsplit

ARCHIVE_PREFIX = "https://web.archive.org/web/"
ARCHIVE_HOST = "web.archive.org"
ISO_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
CAPTURE_PATH_RE = re.compile(r"/web/(\d{14})id_/.+")


def _parse_archive_copy(archive_copy: date | str) -> date:
    if type(archive_copy) is date:
        return archive_copy
    if isinstance(archive_copy, str) and ISO_DATE_RE.fullmatch(archive_copy):
        try:
            return date.fromisoformat(archive_copy)
        except ValueError as error:
            raise ValueError(f"invalid archive_copy date: {archive_copy!r}") from error
    raise ValueError(f"invalid archive_copy: {archive_copy!r}")


def archive_url(url: str, archive_copy: date | str) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError(f"invalid url: {url!r}")
    day = _parse_archive_copy(archive_copy).strftime("%Y%m%d")
    return f"{ARCHIVE_PREFIX}{day}id_/{url}"


def capture_date(final_url: str, archive_copy: date | str) -> date:
    expected = _parse_archive_copy(archive_copy)
    if not isinstance(final_url, str) or not final_url.strip():
        raise ValueError(f"invalid archive final URL: {final_url!r}")
    parsed = urlsplit(final_url)
    if parsed.scheme != "https" or parsed.netloc.lower() != ARCHIVE_HOST:
        raise ValueError(f"not a web.archive.org capture URL: {final_url!r}")
    match = CAPTURE_PATH_RE.fullmatch(parsed.path)
    if match is None:
        raise ValueError(f"missing 14-digit id_ capture timestamp in {final_url!r}")
    try:
        captured = datetime.strptime(match.group(1), "%Y%m%d%H%M%S").date()
    except ValueError as error:
        raise ValueError(f"invalid capture timestamp in {final_url!r}") from error
    if captured != expected:
        raise ValueError(f"capture date {captured.isoformat()} differs from {expected.isoformat()}")
    return captured
