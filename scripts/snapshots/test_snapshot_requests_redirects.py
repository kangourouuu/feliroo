import email.message
import importlib.util
import io
import sys
import unittest
import urllib.error
import urllib.response
from pathlib import Path
from typing import Any

DIR = Path(__file__).resolve().parent


def load_requests() -> Any:
    spec: Any = importlib.util.spec_from_file_location(
        "snapshot_requests", DIR / "snapshot-requests.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(spec.name, None)
        raise
    return mod


def hdrs(items: dict[str, str] | None = None) -> email.message.Message:
    msg = email.message.Message()
    for k, v in (items or {}).items():
        msg[k] = v
    return msg


def redir(url: str, loc: str, code: int = 302) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, "Redirect", hdrs({"Location": loc}), io.BytesIO(b""))


class FakeRedirectHandler:
    handler_order = 100

    def __init__(self, location: str) -> None:
        self.location, self.parent = location, None
        self.requests: list[str] = []

    def add_parent(self, parent: Any) -> None:
        self.parent = parent

    def __lt__(self, other: Any) -> bool:
        return self.handler_order < getattr(other, "handler_order", 500)

    def _reply(self, req: Any) -> Any:
        self.requests.append(req.full_url)
        resp: Any = urllib.response.addinfourl(
            io.BytesIO(b""), hdrs({"Location": self.location}), req.full_url, 301
        )
        resp.msg = "Moved Permanently"
        return resp

    https_open = http_open = _reply


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, sec: float) -> None:
        self.now += sec


class FakeResp:
    def __init__(self, url: str, body: bytes) -> None:
        self._url, self._chunks, self.status, self.headers = url, [body], 200, hdrs()

    def read1(self) -> bytes:
        return self._chunks.pop(0) if self._chunks else b""

    def geturl(self) -> str:
        return self._url

    def close(self) -> None:
        return None


class FakeOpener:
    def __init__(self, handler: Any, clock: FakeClock) -> None:
        self._handler, self.clock = handler, clock
        self.calls: list[tuple[str, float]] = []

    def open(self, req: Any, timeout: float | None = None) -> Any:
        self.calls.append((req.full_url, self.clock.now))
        reply = self._handler(req.full_url)
        if isinstance(reply, Exception):
            raise reply
        return reply


class SnapshotRequestsRedirectsTests(unittest.TestCase):
    mod: Any

    def setUp(self) -> None:
        self.mod = load_requests()

    def sess(self, handler: Any) -> tuple[Any, FakeOpener, FakeClock]:
        c = FakeClock()
        o = FakeOpener(handler, c)
        return self.mod.RequestSession(opener=o, clock=c, sleep=c.sleep), o, c

    def test_build_opener_does_not_follow_301_and_raises_http_error_with_location(self) -> None:
        h = FakeRedirectHandler("https://dest.gov/new")
        opener = self.mod.build_opener(h)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            opener.open("https://src.gov/old", timeout=30)
        with ctx.exception:
            self.assertEqual(301, ctx.exception.code)
            self.assertEqual("https://dest.gov/new", ctx.exception.headers["Location"])
        self.assertEqual(["https://src.gov/old"], h.requests)

    def test_same_host_relative_redirect_checked_and_records_final_url(self) -> None:
        routes: dict[str, Any] = {
            "https://a.gov/robots.txt": FakeResp(
                "https://a.gov/robots.txt", b"User-agent: *\nDisallow: /no\n"
            ),
            "https://a.gov/dir/old": redir("https://a.gov/dir/old", "new-page"),
            "https://a.gov/to-no": redir("https://a.gov/to-no", "/no"),
        }
        s, o, _ = self.sess(lambda u: routes.get(u, FakeResp(u, b"final")))
        ok = s.fetch("https://a.gov/dir/old")
        self.assertIsNone(ok.error)
        self.assertEqual("https://a.gov/dir/new-page", ok.url)
        self.assertEqual(b"final", ok.body)
        self.assertIsNotNone(s.fetch("https://a.gov/to-no").error)
        self.assertNotIn("https://a.gov/no", [c[0] for c in o.calls])

    def test_cross_host_redirect_reads_target_robots_and_waits_delay(self) -> None:
        rb = b"User-agent: *\nAllow: /ok\nDisallow: /no\n"
        routes: dict[str, Any] = {
            "https://a.gov/robots.txt": FakeResp("https://a.gov/robots.txt", b""),
            "https://b.gov/robots.txt": FakeResp("https://b.gov/robots.txt", rb),
            "https://a.gov/to-ok": redir("https://a.gov/to-ok", "https://b.gov/ok"),
            "https://a.gov/to-no": redir("https://a.gov/to-no", "https://b.gov/no"),
        }
        s, o, _ = self.sess(lambda u: routes.get(u, FakeResp(u, b"cross")))
        ok = s.fetch("https://a.gov/to-ok")
        self.assertIsNone(ok.error)
        self.assertEqual("https://b.gov/ok", ok.url)
        b_calls = [c for c in o.calls if c[0].startswith("https://b.gov/")]
        self.assertEqual(["https://b.gov/robots.txt", "https://b.gov/ok"], [c[0] for c in b_calls])
        self.assertGreaterEqual(b_calls[1][1] - b_calls[0][1], 5.0)
        self.assertIsNotNone(s.fetch("https://a.gov/to-no").error)
        self.assertNotIn("https://b.gov/no", [c[0] for c in o.calls])

    def test_non_https_redirect_refused_for_page_and_robots_hops(self) -> None:
        msg = "redirect to a URL that is not https"
        for bad in ("http://allowed.gov/p", "file:///etc/hosts"):
            s, o, _ = self.sess(
                lambda u, loc=bad: FakeResp(u, b"") if u.endswith("/robots.txt") else redir(u, loc)
            )
            self.assertEqual(msg, s.fetch("https://a.gov/start").error)
            self.assertNotIn(bad, [c[0] for c in o.calls])
            rs, ro, _ = self.sess(lambda u, loc=bad: redir(u, loc))
            self.assertEqual(msg, rs.fetch("https://a.gov/start").error)
            self.assertEqual(["https://a.gov/robots.txt"], [c[0] for c in ro.calls])

    def test_five_redirects_succeed_six_and_self_redirect_fail(self) -> None:
        def chain(n: int) -> Any:
            def h(u: str) -> Any:
                if u.endswith("/robots.txt"):
                    return FakeResp(u, b"")
                i = int(u.rsplit("/h", 1)[1])
                return redir(u, f"https://c.gov/h{i + 1}") if i < n else FakeResp(u, b"done")

            return h

        ok = self.sess(chain(5))[0].fetch("https://c.gov/h0")
        self.assertIsNone(ok.error)
        self.assertEqual("https://c.gov/h5", ok.url)
        self.assertEqual(
            "more than 5 redirects", self.sess(chain(6))[0].fetch("https://c.gov/h0").error
        )
        loop, lo, _ = self.sess(
            lambda u: FakeResp(u, b"") if u.endswith("/robots.txt") else redir(u, u)
        )
        self.assertEqual("more than 5 redirects", loop.fetch("https://loop.gov/x").error)
        self.assertEqual(6, sum(1 for c in lo.calls if c[0] == "https://loop.gov/x"))


if __name__ == "__main__":
    unittest.main()
