import email
import gzip
import importlib.util
import sys
import unittest
import urllib.error
import urllib.robotparser
from pathlib import Path
from typing import Any
from unittest.mock import patch

import yaml

DIR = Path(__file__).resolve().parent
SOURCES_YAML = DIR.parents[1] / "data" / "sources.yaml"


def load_requests() -> Any:
    path = DIR / "snapshot-requests.py"
    spec: Any = importlib.util.spec_from_file_location("snapshot_requests", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def delay_robots(delays: dict[str, Any], extra: dict[str, bytes] | None = None) -> Any:
    def reply(u: str) -> Any:
        rules = f"User-agent: *\nCrawl-delay: {delays.get(u.split('/')[2], 0)}\n".encode()
        return FakeResp([(extra or {}).get(u, rules if "robots" in u else b"ok")])

    return reply


def err(url: str, code: int, loc: str = "") -> urllib.error.HTTPError:
    h = email.message_from_string(f"Location: {loc}\n" if loc else "")
    return urllib.error.HTTPError(url, code, f"HTTP {code}", h, None)


class FakeResp:
    def __init__(self, chunks, hdr="", net=None, step=0.0, inf=False, read_err=None):
        self._chunks, self.status = list(chunks), 200
        self.headers, self._net, self._step = email.message_from_string(hdr), net, step
        self._inf, self._read_err, self.closed = inf, read_err, False

    def read1(self) -> bytes:
        if self._net and self._step:
            self._net.now += self._step
        if self._read_err is not None:
            raise self._read_err
        return b"x" if self._inf else (self._chunks.pop(0) if self._chunks else b"")

    def close(self) -> None:
        self.closed = True


class FakeNet:
    def __init__(self, handler: Any) -> None:
        self._handler, self.now = handler, 0.0
        self.sleeps: list[float] = []
        self.calls: list[tuple[str, dict[str, str], float | None, float]] = []

    def sleep(self, sec: float) -> None:
        self.sleeps.append(sec)
        self.now += sec

    def open(self, req: Any, timeout: float | None = None) -> Any:
        self.calls.append((req.full_url, dict(req.header_items()), timeout, self.now))
        reply = self._handler(req.full_url)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def urls(self, sub: str = "") -> list[str]:
        return [c[0] for c in self.calls if sub in c[0]]


class SnapshotRequestsRobotsAndRateTests(unittest.TestCase):
    mod: Any

    def setUp(self) -> None:
        self.mod = load_requests()

    def sess(self, handler: Any) -> tuple[Any, FakeNet]:
        net = FakeNet(handler)
        return self.mod.RequestSession(opener=net, clock=lambda: net.now, sleep=net.sleep), net

    def test_robots_404_and_errors(self) -> None:
        r = b"\xef\xbb\xbfUser-agent: *\nDisallow: /private/\n"
        s, n = self.sess(lambda u: FakeResp([r if "robots" in u else b"ok"]))
        with patch.object(urllib.robotparser.RobotFileParser, "read", side_effect=AssertionError):
            self.assertTrue(s.fetch("https://a.gov/private/p").error)
            self.assertIsNone(s.fetch("https://a.gov/public/p").error)
        self.assertEqual(["https://a.gov/robots.txt", "https://a.gov/public/p"], n.urls())
        s4, n4 = self.sess(lambda u: err(u, 404) if "robots" in u else FakeResp([b"ok"]))
        self.assertIsNone(s4.fetch("https://open.gov/p").error)
        self.assertEqual(["https://open.gov/robots.txt", "https://open.gov/p"], n4.urls())
        fails: list[Any] = [err("https://x.gov/robots.txt", c) for c in (403, 429, 410, 503)]
        for f in [*fails, urllib.error.URLError("dns"), err("https://x.gov/", 302, "https://[bad")]:
            sx, nx = self.sess(lambda _u, e=f: e)
            self.assertTrue(sx.fetch("https://x.gov/p").error)
            self.assertEqual(["https://x.gov/robots.txt"], nx.urls())
        for lim, ok in ((5, True), (6, False)):
            sr, nr = self.sess(lambda u, m=lim: self._hop_reply(u, m))
            got = sr.fetch("https://r.gov/p").error is None
            self.assertEqual((ok, ok), (got, "https://r.gov/p" in nr.urls()))

    def _hop_reply(self, u: str, lim: int) -> Any:
        if "robots" in u:
            return err(u, 301, "/h1")
        if "/h" in u and (i := int(u.rsplit("/h", 1)[1])) < lim:
            return err(u, 302, f"/h{i + 1}")
        return FakeResp([b""])

    def test_only_the_ecfr_sources_may_read_the_disallowed_api_path(self) -> None:
        b, o = "https://www.ecfr.gov", "https://other.gov"
        r = b"User-agent: *\nDisallow: /api/versioner/v1/full/\nDisallow: /search\nDisallow: /current/\n"
        api = f"{b}/api/versioner/v1/full/2026-12-22/title-8.xml?part=265&section=265.1"
        rd = f"{b}/api/versioner/v1/full/2026-12-22/title-8.xml?part=1"
        rt: dict[str, Any] = {
            **{f"{host}/robots.txt": FakeResp([r]) for host in (b, o)},
            api: FakeResp([gzip.compress(b"<DIV8>ok</DIV8>")], "Content-Encoding: gzip\n"),
            rd: err(rd, 302, f"{b}/current/t8"),
        }
        s, n = self.sess(lambda u: rt.get(u, FakeResp([b"ok"])))
        res = s.fetch(api, source_id="ecfr-8-265-1")
        self.assertEqual((None, b"<DIV8>ok</DIV8>"), (res.error, res.body))
        self.assertEqual({"User-agent": "feliroo", "Accept-encoding": "gzip"}, n.calls[1][1])
        self.assertGreaterEqual(n.calls[1][3] - n.calls[0][3], 5.0)
        bad = [(api, "x"), (f"{b}/search", "ecfr-8-265-1"), (f"{b}/current/t8", "ecfr-8-265-1")]
        bad += [(f"{o}/api/versioner/v1/full/x", "ecfr-8-265-1"), (rd, "ecfr-8-265-1")]
        self.assertTrue(all(s.fetch(u, source_id=sid).error for u, sid in bad))
        self.assertNotIn(f"{b}/current/t8", n.urls())
        s5, n5 = self.sess(lambda u: err(u, 503))
        ok, pre = self.mod.ECFR_ALLOWED_SOURCES, self.mod.ECFR_FULL_PREFIX
        self.assertTrue(all(s5.fetch(api, source_id=i).error for i in ok))
        self.assertEqual([f"{b}/robots.txt"], n5.urls())
        srcs = yaml.safe_load(SOURCES_YAML.read_text("utf-8"))["sources"]
        self.assertEqual(ok, {x["id"] for x in srcs if x.get("fetch_url", "").startswith(pre)})

    def test_user_agent_delay_crawl_delay_and_ecfr_titles(self) -> None:
        tb = b'{"titles":[{"number":8,"up_to_date_as_of":"2026-12-22"}]}'
        tu, pre = self.mod.ECFR_TITLES_URL, self.mod.ECFR_API_PREFIX
        s, n = self.sess(delay_robots({"a.gov": 2, "b.gov": 10}, {tu: tb}))
        for u in ["https://a.gov:443/", "https://a.gov/", "https://B.gov/", "https://fr.gov/"]:
            self.assertIsNone(s.fetch(u).error)
        dates, e = self.mod.fetch_ecfr_titles(s)
        tpl = "https://www.ecfr.gov/api/versioner/v1/full/{ecfr_date}/title-8.xml?part=265"
        resolved, dt = self.mod.resolve_ecfr_url(tpl, dates)
        self.assertEqual((None, "2026-12-22", False), (e, dt, "{" in resolved))
        with self.assertRaises(KeyError):
            self.mod.resolve_ecfr_url(tpl.replace("title-8", "title-99"), dates)
        for u, h, t, _ in n.calls:
            zipped = {"Accept-encoding": "gzip"} if u.startswith(pre) else {}
            self.assertEqual(({"User-agent": "feliroo"} | zipped, 30.0), (h, t))
        self.assertEqual([0.0, 5.0, 10.0], [c[3] for c in n.calls if "a.gov" in c[0]])
        self.assertEqual([10.0, 20.0], [c[3] for c in n.calls if "b.gov" in c[0].lower()])

    def test_a_host_with_a_crawl_delay_over_the_maximum_is_skipped(self) -> None:
        over = {"h.gov": 86400, "l61.gov": 61, "big.gov": 10**400, "huge.gov": "9" * 5000}
        s, n = self.sess(delay_robots(over | {"l60.gov": 60}))
        m86, m61 = (f"Crawl-delay of {v} seconds is longer than 60" for v in (86400, 61))
        self.assertEqual([m86, m61], [s.fetch(f"https://{h}/p").error for h in list(over)[:2]])
        self.assertIsNone(s.fetch("https://o.gov/p").error or s.fetch("https://l60.gov/p").error)
        self.assertTrue(all(s.fetch(f"https://{h}/p").error for h in over for _ in range(2)))
        self.assertEqual([1] * len(over), [len(n.urls(h)) for h in over])
        self.assertTrue(all(sec <= 60.0 for sec in n.sleeps))

    def test_timeout_deadline_short_body_and_read_errors_fail_safely(self) -> None:
        u, zipped, hc = "https://s.gov", "Content-Encoding: gzip\n", self.mod.http.client
        s, n = self.sess(lambda x: sp.get(x, FakeResp([b"ok"])))
        slow, sr = (FakeResp([], net=n, step=10.0, inf=True) for _ in range(2))
        gz, tu = gzip.compress(b"hello world"), self.mod.ECFR_TITLES_URL
        sp: dict[str, Any] = {
            f"{u}/slow": slow,
            f"{u}/fast": FakeResp([b"a", b"b"], net=n, step=10.0),
            f"{u}/short": FakeResp([b"abc"], "Content-Length: 10\n"),
            f"{u}/badlength": FakeResp([b"abc"], "Content-Length: ten\n"),
            f"{u}/timeout": TimeoutError("timed out"),
            f"{u}/badstatus": hc.BadStatusLine("BAD"),
            f"{u}/badloc": err(f"{u}/badloc", 302, "https://[bad"),
            f"{u}/cutgz": FakeResp([gz[:-8]], zipped),
            f"{u}/badgz": FakeResp([gz[:10] + b"\xff\xff"], zipped),
            "https://sr.gov/robots.txt": sr,
            "https://cut.gov/robots.txt": FakeResp([], read_err=hc.IncompleteRead(b"x")),
            "https://bad.gov/robots.txt": hc.BadStatusLine("BAD"),
            tu: FakeResp([gz[:-8]], zipped),
        }
        self.assertTrue(s.fetch(f"{u}/slow").error and slow.closed)
        self.assertIsNone(s.fetch(f"{u}/fast").error)
        for p in ("timeout", "short", "badlength", "badstatus", "cutgz", "badgz", "badloc"):
            self.assertTrue(s.fetch(f"{u}/{p}").error)
        self.assertTrue(s.fetch("https://sr.gov/p").error and sr.closed)
        for h in ("cut.gov", "bad.gov"):
            self.assertTrue(s.fetch(f"https://{h}/p1").error and s.fetch(f"https://{h}/p2").error)
            self.assertEqual([f"https://{h}/robots.txt"], n.urls(h))
        self.assertIn("EOFError", str(self.mod.fetch_ecfr_titles(s)[1]))
        sp[tu] = FakeResp([b'{"titles":[1]}'])
        self.assertIn("AttributeError", str(self.mod.fetch_ecfr_titles(s)[1]))
