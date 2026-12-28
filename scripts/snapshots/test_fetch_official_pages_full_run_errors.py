import contextlib
import io
import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

DIR = Path(__file__).resolve().parent


class FullRunErrorsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = str(DIR / "test_fetch_official_pages_fetch_url_and_references.py")
        cls.h = SimpleNamespace(**runpy.run_path(p))
        cls.req_m = cls.h.load_mod("snapshot_requests", "snapshot-requests.py")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out, self.src = self.root / "s", self.root / "o", self.root / "s.yaml"
        self.snaps.mkdir()
        self.argv = ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out)]

    def test_full_run_source_errors_keep_old_files_and_finish_zero(self):
        mk, store = self.h.mk, self.h.load_mod("snapshot_store", "snapshot-store.py")
        a, base = "https://a.gov", "https://www.ecfr.gov/api/versioner/v1/full"
        fr = "https://www.federalregister.gov/api/v1/documents/1.json"
        e_u = f"{base}/{{ecfr_date}}/title-8.xml"
        srcs = [mk(f"s{i}", f"{a}/{i}", str(i)) for i in (1, 2, 3)]
        srcs += [mk("fr", f"{a}/fr", "r", fetch_url=fr), mk("pdf", f"{a}/d.pdf", "t")]
        srcs.append(mk("ecfr-8-265-1", f"{a}/t8", "1", fetch_url=e_u))
        self.src.write_text(json.dumps({"sources": srcs}), encoding="utf-8")
        for sid in ("s2", "fr", "ecfr-8-265-1", "pdf"):
            store.write_snapshot(self.snaps / f"{sid}.md", sid, "live", "2026-12-01", a, a, "old\n")
        rt = {f"{a}/{i}": f"<title>P</title><main><p>{i}</p></main>".encode() for i in (1, 2, 3)}
        rt[fr] = b"<p>x</p>"
        rt[self.req_m.ECFR_TITLES_URL] = (self.h.FIXTURES / "ecfr-titles.json").read_bytes()
        rt |= {e_u.replace("{ecfr_date}", "2026-12-22"): b"<bad>", f"{a}/d.pdf": b"%PDF-1.4\ntrunc"}
        run_m = self.h.load_mod("snapshot_run", "snapshot-run.py")
        real_ex = run_m._extractors.extract_content
        cli = self.h.load_mod("fetch_official_pages", "fetch-official-pages.py")
        _, op = self.h.make_session(self.req_m, rt)

        def fail_s2(r, u="", fb=None):
            if u.endswith("/2"):
                raise RuntimeError("boom")
            return real_ex(r, u, fb)

        kw = {"sources_path": self.src, "opener": op, "clock": lambda: op.now, "sleep": op.sleep}
        with (
            patch.object(run_m._extractors, "extract_content", side_effect=fail_s2),
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            code = cli.main(self.argv, **kw)
        st = json.loads((self.out / "status.json").read_text(encoding="utf-8"))
        self.assertEqual((0, "saved", "saved"), (code, st["s1"]["result"], st["s3"]["result"]))
        for k in ("s2", "fr", "ecfr-8-265-1", "pdf"):
            self.assertTrue(st[k]["result"] == "kept" and st[k]["reason"].startswith("error: "))

    def test_missing_packages_tz_unreadable_sources_and_write_error_exit_three(self):
        self.src.write_text(
            json.dumps({"sources": [self.h.mk("s1", "https://a.gov/1", "ok")]}), encoding="utf-8"
        )
        pkgs = ("yaml", "markdownify", "bs4", "pdfplumber", "snapshot_run")
        tz_err = patch("zoneinfo.ZoneInfo", side_effect=ZoneInfoNotFoundError("no tz"))
        for ctx in (*[patch.dict(sys.modules, {p: None}) for p in pkgs], tz_err):
            with ctx:
                cli = self.h.load_mod("fetch_official_pages", "fetch-official-pages.py")
                _, op = self.h.make_session(self.req_m, {"https://a.gov/1": b"<p>ok</p>"})
                with contextlib.redirect_stderr(io.StringIO()):
                    c = cli.main(self.argv, sources_path=self.src, opener=op)
                self.assertEqual((3, [], False), (c, op.urls, (self.out / "status.json").exists()))
        cli = self.h.load_mod("fetch_official_pages", "fetch-official-pages.py")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(3, cli.main(self.argv, sources_path=self.root / "missing.yaml"))
        out_m = self.h.load_mod("snapshot_output", "snapshot-output.py")
        _, op = self.h.make_session(
            self.req_m, {"https://a.gov/1": b"<title>P</title><main><p>ok</p></main>"}
        )
        with (
            patch.object(out_m._store, "atomic_write_bytes", side_effect=OSError("disk full")),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            c3 = cli.main(self.argv, sources_path=self.src, opener=op)
        self.assertEqual((3, False), (c3, (self.out / "status.json").exists()))
