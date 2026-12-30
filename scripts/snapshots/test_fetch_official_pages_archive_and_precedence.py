import json
import runpy
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

DIR = Path(__file__).resolve().parent
ARCH_DAY, RUN_DAY = date(2025, 8, 27), date(2026, 12, 18)
WEB, EG = "https://web.archive.org/web", "https://example.gov"
OK_H = b"<html><head><title>P</title></head><body><main><p>ok</p></main></body></html>"
BAD_H = b"<html><head><title>P</title></head><body><main><p>wrong</p></main></body></html>"
H = SimpleNamespace(
    **runpy.run_path(str(DIR / "test_fetch_official_pages_fetch_url_and_references.py"))
)


def make_ua(req_m: Any, routes: dict[str, Any]) -> tuple[Any, Any]:
    sess, op = H.make_session(req_m, routes)
    calls, orig = list[tuple[str, str | None]](), op.open

    def rec(req: Any, timeout: float | None = None) -> Any:
        calls.append((req.full_url, req.get_header("User-agent")))
        return orig(req, timeout=timeout)

    op.open, op.calls = rec, calls
    return sess, op


class ArchiveAndPrecedenceTests(unittest.TestCase):
    req_m = H.load_mod("snapshot_requests", "snapshot-requests.py")
    run_m = H.load_mod("snapshot_run", "snapshot-run.py")
    out_m = H.load_mod("snapshot_output", "snapshot-output.py")
    store_m = out_m._store

    def run_one(self, sess, src, old=None):
        return self.run_m.fetch_source_outcome(sess, src, None, None, old, RUN_DAY)

    def test_live_refusals_fall_back_to_archive_using_cited_url_and_ua(self) -> None:
        he, rob = H.http_err, "https://web.archive.org/robots.txt"
        u, dis, dm = (
            "https://a.gov/p",
            b"User-agent: *\nDisallow: /p\n",
            "disallowed by robots.txt: ",
        )
        hops = {
            f"https://a.gov/{i}": he(f"https://a.gov/{i}", 302, f"https://a.gov/{i + 1}")
            for i in range(6)
        }
        r1, rb = he(u, 302, "https://b.gov/p"), "https://b.gov/robots.txt"
        tit = b"<title>Just a moment...</title><main><p>ok</p></main>"
        cases = (
            ("403", {u: he(u, 403)}, "HTTP 403"),
            ("rob", {"https://a.gov/robots.txt": dis}, f"{dm}{u}"),
            ("net", {u: OSError("x")}, "request error: OSError: x"),
            ("hop_r", {u: r1, rb: dis}, f"{dm}https://b.gov/p"),
            ("hop_h", {u: he(u, 302, "http://a.gov/p")}, "redirect to a URL that is not https"),
            ("hops", hops, "more than 5 redirects"),
            ("phr", {"https://a.gov/alt": BAD_H}, "must_contain"),
            ("emp", {u: b"<title>E</title><main></main>"}, "empty text"),
            ("tit", {u: tit}, "challenge page: Just a moment..."),
        )
        for name, base_rt, want in cases:
            cited = "https://a.gov/0" if name == "hops" else u
            au, fu = f"{WEB}/20250827id_/{cited}", f"{WEB}/20250827123456id_/{cited}"
            rt = dict(base_rt) | {rob: he(rob, 404), au: he(au, 302, fu), fu: OK_H}
            sess, op = make_ua(self.req_m, rt)
            kw = {"fetch_url": "https://a.gov/alt"} if name == "phr" else {}
            copy = "2025-08-27" if name == "phr" else ARCH_DAY
            o = self.run_one(sess, H.mk("s1", cited, "ok", archive_copy=copy, **kw))
            got = (o.result, o.reason, o.origin, o.captured_on)
            self.assertEqual(("saved", "", "archive", ARCH_DAY), got, name)
            g2 = (o.live_reason, o.phrase_failed, o.fetched_url, o.ecfr_date)
            self.assertEqual((want, False, fu, None), g2, name)
            self.assertLess(op.urls.index(rob), op.urls.index(au), name)
            self.assertTrue(all(ua == "feliroo" for x, ua in op.calls if "web.archive.org" in x))

    def test_archive_pdf_allowed_redirect_and_shrink_skip(self) -> None:
        fr = "https://www.federalregister.gov/api/v1/documents/1.json"
        cited, u = "https://www.federalregister.gov/d", "https://a.gov/p"
        au, fu = f"{WEB}/20250827id_/{cited}", f"{WEB}/20250827123456id_/{cited}"
        pdf = (H.FIXTURES / "price-table-2027-drug-tiers.pdf").read_bytes()
        rt = {fr: H.http_err(fr, 503), au: H.http_err(au, 302, fu), fu: pdf}
        src = H.mk("fr", cited, "Patient-Centered", fetch_url=fr, archive_copy=ARCH_DAY)
        o = self.run_one(make_ua(self.req_m, rt)[0], src)
        self.assertEqual(
            ("saved", "archive", None, fu), (o.result, o.origin, o.ecfr_date, o.fetched_url)
        )
        self.assertIn("Patient-Centered Benefit Designs", o.text)
        ls, lop = make_ua(
            self.req_m, {u: H.http_err(u, 302, "https://b.gov/q"), "https://b.gov/q": OK_H}
        )
        lo = self.run_one(ls, H.mk("l1", u, "ok", archive_copy=ARCH_DAY))
        self.assertEqual(
            ("saved", "live", "https://b.gov/q"), (lo.result, lo.origin, lo.fetched_url)
        )
        ss, sop = make_ua(self.req_m, {u: OK_H})
        so = self.run_one(ss, H.mk("sh", u, "ok", archive_copy=ARCH_DAY), old="ok " * 100)
        self.assertEqual(
            ("kept", "shrink", False, None), (so.result, so.reason, so.phrase_failed, so.origin)
        )
        self.assertFalse(any("web.archive.org" in x for x in lop.urls + sop.urls))

    def test_archive_rejects_bad_timestamps_and_tracks_phrase_failed(self) -> None:
        he, u = H.http_err, "https://a.gov/p"
        au, bad = f"{WEB}/20250827id_/{u}", f"{WEB}/20250901000000id_/{u}"
        fu, f4 = f"{WEB}/20250827123456id_/{u}", he(u, 403)
        s1 = H.mk("s1", u, "ok", archive_copy=ARCH_DAY)
        cases = (
            ({u: f4, au: he(au, 302, bad), bad: OK_H}, s1, "old", "kept", "differs from", False),
            ({u: f4, au: OK_H}, s1, None, "no-file", "missing 14-digit", False),
            ({u: BAD_H, au: he(au, 503)}, s1, None, "no-file", "HTTP 503", False),
            ({u: f4, au: he(au, 302, fu), fu: BAD_H}, s1, None, "no-file", "must_contain", True),
            ({u: BAD_H}, H.mk("s5", u, "ok"), None, "no-file", "must_contain", True),
        )
        for rt, src, old, w_res, w_sub, w_pf in cases:
            o = self.run_one(make_ua(self.req_m, rt)[0], src, old=old)
            self.assertEqual((w_res, w_pf), (o.result, o.phrase_failed))
            self.assertIn(w_sub, o.reason)

    def test_output_precedence_for_archive_live_and_manual(self) -> None:
        r = Path(self.enterContext(tempfile.TemporaryDirectory()))
        snaps, out = r / "s", r / "o"
        snaps.mkdir()
        so, ax = self.run_m.SourceOutcome, f"{WEB}/20250827120000id_/x"
        af, d2 = f"{WEB}/20250901120000id_/{EG}/a-arch", date(2025, 9, 1)

        def ao(s, d=ARCH_DAY, t="a\n", f=ax, e=None, lr="HTTP 403"):
            return so(s, "saved", "", "archive", d, RUN_DAY, t, f, e, live_reason=lr)

        def lo(s, t="new\n"):
            return so(s, "saved", "", "live", RUN_DAY, RUN_DAY, t, f"{EG}/{s}")

        nolr = SimpleNamespace(**vars(ao("a-nolr")))
        del nolr.live_reason
        days = {"live": "2026-12-10", "manual": "2026-12-05", "archive": "2025-08-27"}
        m5, a2 = "2026-12-05", "2025-09-01"
        rows = (
            ("a-new", None, ao("a-new", e="2026-12-17"), "archive", "2025-08-27", "saved", ""),
            ("a-live", "live", ao("a-live"), "live", "2026-12-10", "kept", "HTTP 403"),
            ("a-nolr", "live", nolr, "live", "2026-12-10", "kept", "archive copy not used"),
            ("a-man", "manual", ao("a-man", lr="HTTP 503"), "manual", m5, "kept", "HTTP 503"),
            ("a-arch", "archive", ao("a-arch", d2, "sa\n", af), "archive", a2, "saved", ""),
            ("l-man", "manual", lo("l-man"), "manual", m5, "kept", "manual file kept"),
            ("l-arch", "archive", lo("l-arch"), "live", "2026-12-18", "saved", ""),
            ("l-live", "live", lo("l-live", "sl\n"), "live", "2026-12-10", "unchanged", ""),
        )
        olds, outs = {}, {}
        for sid, orig, outcome, *_ in rows:
            outs[sid] = outcome
            if orig is not None:
                u = f"{EG}/{sid}"
                body = "sl\n" if sid == "l-live" else ("sa\n" if sid == "a-arch" else f"{sid}\n")
                self.store_m.write_snapshot(snaps / f"{sid}.md", sid, orig, days[orig], u, u, body)
                olds[sid] = (snaps / f"{sid}.md").read_bytes()
        srcs = [{"id": s, "url": f"{EG}/{s}"} for s in outs]
        self.out_m.write_output(out, snaps, srcs, outs, RUN_DAY)
        st = json.loads((out / "status.json").read_text(encoding="utf-8"))
        for sid, _, _, wo, wc, wr, wwhy in rows:
            got = tuple(st[sid][k] for k in self.out_m.STATUS_KEYS)
            self.assertEqual((wo, wc, "2026-12-18", wr, wwhy), got)
            if wr in ("kept", "unchanged"):
                self.assertEqual(olds[sid], (out / f"{sid}.md").read_bytes())
        nm = self.store_m.read_snapshot(out / "a-new.md")[0]
        am = self.store_m.read_snapshot(out / "a-arch.md")[0]
        gn = (nm["origin"], str(nm["captured_on"]), "ecfr_date" in nm)
        self.assertEqual(("archive", "2025-08-27", False), gn)
        self.assertNotEqual(olds["a-arch"], (out / "a-arch.md").read_bytes())
        ga = (am["origin"], str(am["captured_on"]), am["fetched_url"], "ecfr_date" in am)
        self.assertEqual(("archive", a2, af, False), ga)
