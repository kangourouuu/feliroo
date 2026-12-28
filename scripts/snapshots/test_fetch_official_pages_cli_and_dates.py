import contextlib
import io
import json
import runpy
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

DIR = Path(__file__).resolve().parent


class CliOutputAndDatesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = str(DIR / "test_fetch_official_pages_fetch_url_and_references.py")
        cls.h = SimpleNamespace(**runpy.run_path(p))
        cls.req_m = cls.h.load_mod("snapshot_requests", "snapshot-requests.py")
        cls.store = cls.h.load_mod("snapshot_store", "snapshot-store.py")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out, self.src = self.root / "s", self.root / "o", self.root / "s.yaml"
        self.snaps.mkdir()

    def write_src(self, srcs):
        self.src.write_text(json.dumps({"sources": srcs}), encoding="utf-8")

    def status(self):
        return json.loads((self.out / "status.json").read_text(encoding="utf-8"))

    def run_cli(self, routes=None, dt=None, out=None, argv=None):
        cli = self.h.load_mod("fetch_official_pages", "fetch-official-pages.py")
        _, op = self.h.make_session(self.req_m, routes or {})
        args = argv or ["--snapshots-dir", str(self.snaps), "--output-dir", str(out or self.out)]
        kw = {"sources_path": self.src, "opener": op, "clock": lambda: op.now, "sleep": op.sleep}
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(args, **kw, now=(lambda: dt) if dt is not None else None)
        return code, op.urls

    def test_cli_validation_exits_two_before_writing(self):
        cli = self.h.load_mod("fetch_official_pages", "fetch-official-pages.py")
        miss, full, inside = self.root / "missing", self.root / "full", self.snaps / "inside"
        full.mkdir()
        (full / "x").write_text("x", encoding="utf-8")
        s, o, f1, f2 = str(self.snaps), str(self.out), "--snapshots-dir", "--output-dir"
        p1 = (
            ["--unknown"],
            [],
            [f1, s],
            [f2, o],
            ["--check-only", f2, o],
            ["--check-only", f2, ""],
        )
        p2 = ([f1, a, f2, b] for a, b in (("", o), (s, ""), (str(miss), o)))
        p3 = (["--check-only", f1, a] for a in ("", str(miss)))
        for argv in (*p1, *p2, *p3):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
                cli.main(argv, sources_path=self.src)
            self.assertEqual(2, ctx.exception.code)
        for out_dir in (full, self.snaps, inside):
            self.assertEqual((2, []), self.run_cli(out=out_dir))
        self.assertTrue(not inside.exists() and list(self.snaps.iterdir()) == [])

    def test_output_folder_unchanged_timezone_and_ecfr_titles_once(self):
        mk, store = self.h.mk, self.store
        a, base = "https://a.gov", "https://www.ecfr.gov/api/versioner/v1/full"
        u1 = f"{base}/{{ecfr_date}}/title-8.xml?part=265&section=265.1"
        u2 = f"{base}/{{ecfr_date}}/title-8.xml?part=211"
        rows = [("saved", "n", "new"), ("same", "s", "same"), ("kept", "f", "old")]
        srcs = [mk(i, f"{a}/{p}", t) for i, p, t in [*rows, ("miss", "404", "x")]]
        srcs += [mk("manual", f"{a}/m", "m"), mk("m2", f"{a}/m2", "m2", refresh="manual")]
        srcs += [
            mk("ecfr-8-265-1", "https://www.ecfr.gov/t8", "10", fetch_url=u1),
            mk("ecfr-8-211-1", "https://www.ecfr.gov/t8b", "alien", fetch_url=u2),
            mk("ref", "https://b.org/r", "x", official=False),
        ]
        self.write_src(srcs)
        old_rows = [
            ("same", "live", "2026-12-10", "s", "same"),
            ("kept", "live", "2026-12-10", "f", "old"),
            ("manual", "manual", "2026-12-01", "m", "m"),
            ("gone", "live", "2026-12-01", "r", "r"),
        ]
        for sid, org, day, p, body in old_rows:
            u = f"{a}/{p}"
            store.write_snapshot(self.snaps / f"{sid}.md", sid, org, day, u, u, body)
        man_row = ("manual", "2026-12-01", "2026-12-05", "skipped", "origin: manual")
        old_man = dict(zip(store.STATUS_KEYS, man_row, strict=True))
        (self.snaps / "status.json").write_text(json.dumps({"manual": old_man}), encoding="utf-8")
        (self.snaps / "saved.md").write_text("corrupt", encoding="utf-8")
        before = {p.name: p.read_bytes() for p in self.snaps.iterdir()}
        t8_xml = (self.h.FIXTURES / "ecfr-title-8-section-265-1.xml").read_bytes()
        rt = {
            f"{a}/n": b"<title>P</title><main><p>new</p></main>",
            f"{a}/s": b"<title>P</title><main><p>same</p></main>",
            f"{a}/f": self.h.http_err(f"{a}/f", 503),
            f"{a}/404": self.h.http_err(f"{a}/404", 404),
            self.req_m.ECFR_TITLES_URL: (self.h.FIXTURES / "ecfr-titles.json").read_bytes(),
            u1.replace("{ecfr_date}", "2026-12-22"): t8_xml,
            u2.replace("{ecfr_date}", "2026-12-22"): b"<ECFR><P>alien</P></ECFR>",
        }
        code, urls = self.run_cli(rt, datetime(2026, 12, 19, 1, 0, tzinfo=UTC))
        self.assertEqual((0, 1), (code, urls.count(self.req_m.ECFR_TITLES_URL)))
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.snaps.iterdir()})
        self.assertFalse((self.out / "gone.md").exists())
        self.assertFalse(any(x in u for u in urls for x in ("a.gov/m", "b.org")))
        st = self.status()
        sv, sm = st["saved"], st["same"]
        self.assertEqual(("2026-12-18", "2026-12-18"), (sv["captured_on"], sv["last_checked"]))
        self.assertEqual(("unchanged", "2026-12-10"), (sm["result"], sm["captured_on"]))
        self.assertEqual("2026-12-18", sm["last_checked"])
        self.assertEqual(("kept", "no-file"), (st["kept"]["result"], st["miss"]["result"]))
        self.assertEqual((old_man, "skipped"), (st["manual"], st["m2"]["result"]))
        for f in ("same.md", "manual.md"):
            self.assertEqual(before[f], (self.out / f).read_bytes())
        self.assertNotIn("ref", st)

    def test_failed_ecfr_titles_default_clock_and_skips_titles_when_unneeded(self):
        mk, tu = self.h.mk, self.req_m.ECFR_TITLES_URL
        ecfr_u = "https://www.ecfr.gov/api/versioner/v1/full/{ecfr_date}/title-8.xml"
        ecfr = mk("ecfr-8-265-1", "https://a.gov/t8", "10", fetch_url=ecfr_u)
        self.write_src([ecfr, mk("ok", "https://a.gov/ok", "ok")])
        rt_ok = {"https://a.gov/ok": b"<title>P</title><main><p>ok</p></main>"}
        d0 = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
        c1, _ = self.run_cli({tu: self.h.http_err(tu, 503), **rt_ok})
        d1 = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
        st = self.status()
        e, ok_st = st["ecfr-8-265-1"], st["ok"]
        self.assertEqual((0, "no-file", "HTTP 503"), (c1, e["result"], e["reason"]))
        self.assertEqual(("saved", ok_st["captured_on"]), (ok_st["result"], ok_st["last_checked"]))
        self.assertIn(ok_st["captured_on"], (d0, d1))
        self.write_src([mk("ok", "https://a.gov/ok", "ok"), {**ecfr, "refresh": "manual"}])
        c2, u2 = self.run_cli(rt_ok, out=self.root / "o2")
        c3, u3 = self.run_cli(rt_ok, argv=["--check-only"])
        self.assertTrue(c2 == 0 and tu not in u2 and c3 == 0 and tu not in u3)

    def test_shrink_keeps_old_file_through_main(self):
        u, w = "https://a.gov/ok", self.store.write_snapshot
        self.write_src([self.h.mk("sh", u, "ok")])
        w(self.snaps / "sh.md", "sh", "live", "2026-12-01", u, u, "ok" * 750)
        old_bytes = (self.snaps / "sh.md").read_bytes()
        code, _ = self.run_cli({u: b"<title>P</title><main><p>ok</p></main>"})
        st = self.status()
        self.assertEqual((0, "kept", "shrink"), (code, st["sh"]["result"], st["sh"]["reason"]))
        self.assertEqual(old_bytes, (self.out / "sh.md").read_bytes())
