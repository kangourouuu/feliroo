import importlib.util
import unittest
from pathlib import Path
from typing import Any

DENIED = (
    b"<html><head><title>Notice</title></head>"
    b"<body><h1>Access Denied</h1><p>Permission denied.</p></body></html>"
)


class FetchRejectionsTests(unittest.TestCase):
    h: Any
    req_mod: Any
    run_mod: Any

    @classmethod
    def setUpClass(cls) -> None:
        path = Path(__file__).with_name("test_fetch_official_pages_fetch_url_and_references.py")
        spec: Any = importlib.util.spec_from_file_location("_fetch_run_test_helper", path)
        cls.h = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.h)
        cls.req_mod = cls.h.load_mod("snapshot_requests", "snapshot-requests.py")
        cls.run_mod = cls.h.load_mod("snapshot_run", "snapshot-run.py")

    def run_one(self, sess: Any, src: dict[str, Any], old: str | None) -> Any:
        return self.run_mod.fetch_source_outcome(sess, src, None, None, old, self.h.RUN_DATE)

    def test_non_200_and_session_error_reasons_recorded(self) -> None:
        h, d, src = self.h, self.h.RUN_DATE, self.h.mk("s1", "https://a.gov/p", "hello")
        sess, _ = h.make_session(self.req_mod, {src["url"]: h.http_err(src["url"], 403)})
        k, m = self.run_one(sess, src, "old"), self.run_one(sess, src, None)
        self.assertEqual(("kept", None, d), (k.result, k.origin, k.last_checked))
        self.assertEqual(("no-file", None, d), (m.result, m.text, m.last_checked))
        self.assertTrue(k.reason and m.reason and k.captured_on is None)
        r204 = self.req_mod.FetchResult(url=src["url"], status=204, error=None)
        o204 = self.run_one(type("S", (), {"fetch": lambda *_a, **_k: r204})(), src, None)
        self.assertEqual(("no-file", "HTTP 204"), (o204.result, o204.reason))
        r_u, rob = "https://r.gov/p", b"User-agent: *\nDisallow: /p\n"
        rs, _ = h.make_session(self.req_mod, {"https://r.gov/robots.txt": rob})
        ro = self.run_one(rs, h.mk("r1", r_u, "hello"), "old")
        self.assertEqual(("kept", f"disallowed by robots.txt: {r_u}"), (ro.result, ro.reason))

    def test_missing_must_contain_shrink_empty_and_passing_live(self) -> None:
        h, d = self.h, self.h.RUN_DATE
        html = (h.FIXTURES / "main-and-navigation-usagov-naturalization.html").read_bytes()
        src = h.mk("usa", "https://usa.gov/nat", "United States citizen")
        ds, _ = h.make_session(self.req_mod, {src["url"]: DENIED})
        dk, dn = self.run_one(ds, src, "old"), self.run_one(ds, src, None)
        self.assertEqual(("kept", "must_contain", None), (dk.result, dk.reason, dk.text))
        self.assertEqual(("no-file", "must_contain"), (dn.result, dn.reason))
        osess, _ = h.make_session(self.req_mod, {src["url"]: html})
        o = self.run_one(osess, src, "old archive")
        self.assertEqual(("saved", "", "live", d), (o.result, o.reason, o.origin, o.captured_on))
        self.assertEqual((d, src["url"], None), (o.last_checked, o.fetched_url, o.ecfr_date))
        n = len(o.text) * 2
        sh, half = self.run_one(osess, src, "x" * (n + 1)), self.run_one(osess, src, "x" * n)
        self.assertEqual(("kept", "shrink", "saved"), (sh.result, sh.reason, half.result))
        empty = b"<html><head><title>Notice</title></head><body><script>x</script>  </body></html>"
        es, _ = h.make_session(self.req_mod, {src["url"]: empty})
        ek, en = self.run_one(es, src, "old"), self.run_one(es, src, None)
        self.assertEqual(("kept", "empty text", "no-file"), (ek.result, ek.reason, en.result))
        self.assertEqual("empty text", en.reason)
