import email
import importlib.util
import sys
import tempfile
import unittest
import urllib.error
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

DIR, RUN_DATE = Path(__file__).resolve().parent, date(2026, 12, 18)
FIXTURES, SOURCES_YAML = DIR / "fixtures", DIR.parents[1] / "data" / "sources.yaml"


def load_mod(name: str, filename: str) -> Any:
    spec: Any = importlib.util.spec_from_file_location(name, DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def mk(sid: str, url: str, phrase: str = "ok", **extra: Any) -> dict[str, Any]:
    return {"id": sid, "url": url, "must_contain": phrase, **extra}


def http_err(url: str, code: int, loc: str = "") -> urllib.error.HTTPError:
    hdrs = email.message_from_string(f"Location: {loc}\n" if loc else "")
    return urllib.error.HTTPError(url, code, f"HTTP {code}", hdrs, None)


def make_session(req_mod: Any, routes: dict[str, Any]) -> tuple[Any, Any]:
    class Opener:
        def __init__(self) -> None:
            self.now, self.urls = 0.0, list[str]()

        def sleep(self, sec: float) -> None:
            self.now += sec

        def open(self, req: Any, timeout: float | None = None) -> Any:
            self.urls.append(req.full_url)
            val = routes.get(req.full_url, b"")
            if isinstance(val, Exception):
                raise val
            c, h = [val], email.message_from_string("")
            return SimpleNamespace(
                status=200, headers=h, read1=lambda: c.pop(0) if c else b"", close=lambda: None
            )

    op = Opener()
    return req_mod.RequestSession(opener=op, clock=lambda: op.now, sleep=op.sleep), op


class FetchUrlAndReferencesTests(unittest.TestCase):
    req_mod: Any
    src_mod: Any
    run_mod: Any
    by_id: dict[str, dict[str, Any]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.req_mod = load_mod("snapshot_requests", "snapshot-requests.py")
        cls.src_mod = load_mod("snapshot_sources", "snapshot-sources.py")
        cls.run_mod = load_mod("snapshot_run", "snapshot-run.py")
        cls.by_id = {s["id"]: s for s in cls.src_mod.load_sources(SOURCES_YAML)}

    def run_one(self, sess, src, titles=None, err=None, old=None):
        return self.run_mod.fetch_source_outcome(sess, src, titles, err, old, RUN_DATE)

    def test_load_filter_fetch_url_and_blocked_sources(self) -> None:
        off = {s["id"] for s in self.src_mod.official_sources(self.by_id.values())}
        fet = {s["id"] for s in self.src_mod.fetched_sources(self.by_id.values())}
        self.assertFalse({"sac-library-english-learning", "egace-esl-citizenship"} & (off | fet))
        self.assertTrue({"fda-personal-importation", "edd-unemployment"} <= (off - fet))
        self.assertTrue({"uscis-address-change", "ecfr-8-265-1"} <= fet)
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.yaml"
            bad.write_text("not_sources: []\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                self.src_mod.load_sources(bad)
        page = (FIXTURES / "main-and-navigation-usagov-naturalization.html").read_bytes()
        p, d = "United States citizen", RUN_DATE
        src = mk("b1", "https://a.gov/cited", p, access="blocked", fetch_url="https://a.gov/t")
        a_p, b_q = "https://a.gov/p", "https://b.gov/q"
        b_html = (
            b"<html><head><title>Page B</title></head>"
            b"<main><p>from b United States citizen</p></main></html>"
        )
        rt: dict[str, Any] = {"https://a.gov/t": page, a_p: http_err(a_p, 302, b_q), b_q: b_html}
        rt |= {"https://a.gov/robots.txt": b"", "https://b.gov/robots.txt": b""}
        sess, op = make_session(self.req_mod, rt)
        o = self.run_one(sess, src)
        self.assertEqual(("saved", "", "live", d), (o.result, o.reason, o.origin, o.captured_on))
        self.assertEqual((d, "https://a.gov/t", None), (o.last_checked, o.fetched_url, o.ecfr_date))
        self.assertTrue(src["url"] == "https://a.gov/cited" and src["url"] not in op.urls)
        r = self.run_one(sess, mk("p", a_p, p, access="blocked"))
        self.assertTrue(r.result == "saved" and r.fetched_url == b_q and "from b" in r.text)

    def test_ecfr_titles_missing_title_redirect_and_failed_titles(self) -> None:
        src, base = self.by_id["ecfr-8-265-1"], "https://www.ecfr.gov/api/versioner/v1/full"
        tu = self.req_mod.ECFR_TITLES_URL
        res = f"{base}/2026-12-22/title-8.xml?part=265&section=265.1"
        rob = b"User-agent: *\nDisallow: /api/versioner/v1/full/\n"
        t_b = (FIXTURES / "ecfr-titles.json").read_bytes()
        x_b = (FIXTURES / "ecfr-title-8-section-265-1.xml").read_bytes()
        rt = {"https://www.ecfr.gov/robots.txt": rob, tu: t_b, res: x_b}
        sess, op = make_session(self.req_mod, rt)
        titles, err = self.req_mod.fetch_ecfr_titles(sess)
        o = self.run_one(sess, src, titles, err)
        self.assertEqual(("saved", "", "live", res), (o.result, o.reason, o.origin, o.fetched_url))
        self.assertTrue(not any("{" in u for u in op.urls) and o.ecfr_date == "2026-12-22")
        self.assertIn(src["must_contain"], o.text)
        ms, mop = make_session(self.req_mod, {"https://www.ecfr.gov/robots.txt": rob})
        k = self.run_one(ms, src, {20: "2026-12-22"}, old="old")
        n = self.run_one(ms, src, {20: "2026-12-22"})
        self.assertEqual(("kept", "missing eCFR title 8", []), (k.result, k.reason, mop.urls))
        self.assertEqual(("no-file", "missing eCFR title 8"), (n.result, n.reason))
        u2 = "https://other.gov/n.html"
        html = b"<!DOCTYPE html><meta><p>within 10 days of such change</p>"
        rs, _ = make_session(self.req_mod, {res: http_err(res, 302, u2), u2: html})
        eo = self.run_one(rs, src, titles)
        self.assertTrue(eo.result == "no-file" and not eo.text and eo.reason.startswith("error:"))
        for bad in (http_err(tu, 503), b"not json"):
            page = b"<html><head><title>Page</title></head><p>hi</p></html>"
            fs, _ = make_session(self.req_mod, {tu: bad, "https://o.gov/p": page})
            bt, be = self.req_mod.fetch_ecfr_titles(fs)
            ek, en = self.run_one(fs, src, bt, be, "old"), self.run_one(fs, src, bt, be)
            ok = self.run_one(fs, mk("o", "https://o.gov/p", "hi"), bt, be)
            self.assertEqual(("kept", be, "no-file"), (ek.result, ek.reason, en.result))
            self.assertEqual((be, "saved"), (en.reason, ok.result))

    def test_federal_register_redirect_and_body(self) -> None:
        fr = self.by_id["fr-public-charge-2026"]
        u, rd = fr["fetch_url"], "https://www.federalregister.gov/documents/2026-14539.json"
        body = "https://www.federalregister.gov/documents/full_text/html/2026/07/20/2026-14539.html"
        fj = (FIXTURES / "federal-register-2026-14539.json").read_bytes()
        fb_b = (FIXTURES / "federal-register-2026-14539-body.html").read_bytes()
        routes: dict[str, Any] = {u: fj, body: fb_b}
        sess, op = make_session(self.req_mod, routes)
        o = self.run_one(sess, fr)
        self.assertEqual(("saved", "", body), (o.result, o.reason, o.fetched_url))
        self.assertEqual([u, body], [x for x in op.urls if "robots" not in x])
        self.assertTrue(o.ecfr_date is None and fr["must_contain"] in o.text)
        rs, rop = make_session(self.req_mod, {u: http_err(u, 302, rd), rd: fj, body: fb_b})
        ro = self.run_one(rs, fr)
        self.assertEqual(("saved", body, True), (ro.result, ro.fetched_url, body in rop.urls))
        self.assertTrue("body_html_url" not in ro.text and "rescinds" in ro.text)
        routes[body] = http_err(body, 503)
        fb = self.run_one(sess, fr, old="old")
        self.assertEqual(("kept", "HTTP 503"), (fb.result, fb.reason))

    def test_manual_and_reference_sources_skipped_without_request(self) -> None:
        sess, op = make_session(self.req_mod, {})
        for sid in ("fda-personal-importation", "sac-library-english-learning"):
            sk = self.run_one(sess, self.by_id[sid], old="old")
            self.assertEqual(("skipped", None, RUN_DATE), (sk.result, sk.origin, sk.last_checked))
            self.assertTrue(sk.text is None and op.urls == [])
