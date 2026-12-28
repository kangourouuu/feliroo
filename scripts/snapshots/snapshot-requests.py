import gzip
import http.client
import importlib.util
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

USER_AGENT = "feliroo"
MIN_HOST_DELAY = 5.0
MAX_CRAWL_DELAY = 60.0
REQUEST_TIMEOUT = 30.0
MAX_REDIRECTS = 5
ECFR_API_PREFIX = "https://www.ecfr.gov/api/versioner/"
ECFR_TITLES_URL = "https://www.ecfr.gov/api/versioner/v1/titles.json"
ECFR_FULL_PREFIX = "https://www.ecfr.gov/api/versioner/v1/full/"
ECFR_ALLOWED_SOURCES = frozenset(
    ("ecfr-8-265-1", "ecfr-8-211-1", "ecfr-8-216-4", "ecfr-8-264-5")
) | frozenset(("ecfr-8-316-2", "ecfr-8-316-5", "ecfr-8-334-2", "ecfr-20-422-103"))
TITLE_NUMBER_RE = re.compile(r"/title-(\d+)\.xml")
RobotsEntry = tuple[urllib.robotparser.RobotFileParser | None, str | None]
_robots_spec: Any = importlib.util.spec_from_file_location(
    "snapshot_robots", Path(__file__).with_name("snapshot-robots.py")
)
_robots_module: Any = importlib.util.module_from_spec(_robots_spec)
_robots_spec.loader.exec_module(_robots_module)


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def build_opener(*extra_handlers: Any) -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(NoRedirectHandler(), *extra_handlers)


@dataclass(frozen=True)
class FetchResult:
    url: str
    body: bytes = b""
    status: int = 0
    error: str | None = None


def _next_redirect(
    current: str, err: urllib.error.HTTPError, hop: int
) -> tuple[str | None, str | None]:
    if hop == MAX_REDIRECTS:
        return None, "more than 5 redirects"
    if not (loc := err.headers.get("Location") if err.headers else None):
        return None, f"HTTP {err.code} without Location"
    try:
        nxt = urllib.parse.urljoin(current, loc)
    except ValueError as bad:
        return None, f"redirect to a malformed Location: {bad}"
    if urllib.parse.urlsplit(nxt).scheme.lower() != "https":
        return None, "redirect to a URL that is not https"
    return nxt, None


class RequestSession:
    def __init__(
        self,
        opener: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._opener = opener if opener is not None else build_opener()
        self._clock, self._sleep = clock, sleep
        self._last_request: dict[str, float] = {}
        self._host_delay: dict[str, float] = {}
        self._robots: dict[str, RobotsEntry] = {}

    def _wait_host(self, host: str) -> float:
        delay, prev = self._host_delay.get(host, MIN_HOST_DELAY), self._last_request.get(host)
        if prev is not None and (remaining := delay - (self._clock() - prev)) > 0:
            self._sleep(remaining)
        return self._clock()

    def _build_request(self, url: str) -> urllib.request.Request:
        headers = {"User-Agent": USER_AGENT}
        if url.startswith(ECFR_API_PREFIX):
            headers["Accept-Encoding"] = "gzip"
        return urllib.request.Request(url, headers=headers)

    def _send_one(self, url: str) -> tuple[int, bytes]:
        host = urllib.parse.urlsplit(url).netloc.lower().removesuffix(":443")
        start = self._wait_host(host)
        deadline, self._last_request[host] = start + REQUEST_TIMEOUT, start
        try:
            response = self._opener.open(self._build_request(url), timeout=REQUEST_TIMEOUT)
            chunks: list[bytes] = []
            try:
                while True:
                    if self._clock() > deadline:
                        raise TimeoutError("request exceeded 30 seconds")
                    chunk = response.read1()
                    if self._clock() > deadline:
                        raise TimeoutError("request exceeded 30 seconds")
                    if not chunk:
                        break
                    chunks.append(chunk)
            finally:
                response.close()
            raw, hdrs = b"".join(chunks), response.headers
            if hdrs and (exp := hdrs.get("Content-Length")) is not None and len(raw) < int(exp):
                raise OSError(f"incomplete body: got {len(raw)} of {exp} bytes")
            enc = (hdrs.get("Content-Encoding") or "").lower() if hdrs else ""
            return int(response.status), gzip.decompress(raw) if "gzip" in enc else raw
        finally:
            self._last_request[host] = self._clock()

    def _step(
        self, url: str, hop: int, *, allow_404: bool = False
    ) -> tuple[int, bytes, str | None, str | None]:
        try:
            status, body = self._send_one(url)
            return status, body, None, None if status == 200 else f"HTTP {status}"
        except urllib.error.HTTPError as err:
            with err:
                if allow_404 and err.code == 404:
                    return 404, b"", None, None
                if 300 <= err.code < 400:
                    return err.code, b"", *_next_redirect(url, err, hop)
                return err.code, b"", None, f"HTTP {err.code}"
        except TimeoutError as err:
            return 0, b"", None, f"timeout: {err}"
        except (OSError, http.client.HTTPException, EOFError, ValueError, zlib.error) as err:
            return 0, b"", None, f"request error: {type(err).__name__}: {err}"

    def _parse_robots(self, host: str, lines: list[str]) -> RobotsEntry:
        parser, crawl, error = _robots_module.parse_robots(lines, USER_AGENT, MAX_CRAWL_DELAY)
        self._host_delay[host] = max(MIN_HOST_DELAY, crawl)
        return self._robots.setdefault(host, (parser, error))

    def _ensure_robots(self, host: str) -> RobotsEntry:
        if host in self._robots:
            return self._robots[host]
        url, hop = f"https://{host}/robots.txt", 0
        while True:
            status, body, nxt, error = self._step(url, hop, allow_404=True)
            if nxt is not None:
                url, hop = nxt, hop + 1
                continue
            if error is not None:
                return self._robots.setdefault(host, (None, error))
            lines = [] if status == 404 else body.decode("utf-8-sig", errors="replace").splitlines()
            return self._parse_robots(host, lines)

    def fetch(self, url: str, *, source_id: str | None = None) -> FetchResult:
        current, hop = url, 0
        while True:
            parsed = urllib.parse.urlsplit(current)
            if parsed.scheme.lower() != "https":
                return FetchResult(url=current, error="redirect to a URL that is not https")
            parser, skip_reason = self._ensure_robots(parsed.netloc.lower().removesuffix(":443"))
            if skip_reason is not None or parser is None:
                return FetchResult(url=current, error=skip_reason or "robots.txt skipped host")
            ecfr_ok = source_id in ECFR_ALLOWED_SOURCES and current.startswith(ECFR_FULL_PREFIX)
            if not parser.can_fetch(USER_AGENT, current) and not ecfr_ok:
                return FetchResult(url=current, error=f"disallowed by robots.txt: {current}")
            status, body, nxt, error = self._step(current, hop)
            if nxt is not None:
                current, hop = nxt, hop + 1
                continue
            return FetchResult(url=current, body=body, status=status, error=error)


def parse_ecfr_titles(raw: bytes) -> dict[int, str]:
    items = json.loads(raw.decode("utf-8"))["titles"]
    return {
        int(x["number"]): str(x["up_to_date_as_of"]) for x in items if x.get("up_to_date_as_of")
    }


def resolve_ecfr_url(fetch_url: str, title_dates: Mapping[int, str]) -> tuple[str, str]:
    if (match := TITLE_NUMBER_RE.search(fetch_url)) is None:
        raise ValueError(f"no title number in eCFR URL: {fetch_url}")
    ecfr_date = title_dates[int(match.group(1))]
    return fetch_url.replace("{ecfr_date}", ecfr_date), ecfr_date


def fetch_ecfr_titles(session: RequestSession) -> tuple[dict[int, str] | None, str | None]:
    result = session.fetch(ECFR_TITLES_URL)
    if result.error is not None:
        return None, result.error
    try:
        return parse_ecfr_titles(result.body), None
    except (ValueError, KeyError, TypeError, AttributeError) as err:
        return None, f"error: {type(err).__name__}: {err}"
