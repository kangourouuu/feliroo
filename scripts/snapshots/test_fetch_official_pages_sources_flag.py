import contextlib
import io
import json
import runpy
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

DIR = Path(__file__).resolve().parent


class SourcesFileFlagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        helper = str(DIR / "test_fetch_official_pages_fetch_url_and_references.py")
        cls.h = SimpleNamespace(**runpy.run_path(helper))
        cls.req_m = cls.h.load_mod("snapshot_requests", "snapshot-requests.py")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps = self.root / "snaps"
        self.out = self.root / "out"
        self.snaps.mkdir()

    def write_sources(self, path, sources):
        path.write_text(json.dumps({"sources": sources}), encoding="utf-8")

    def run_main(self, argv, routes, sources_path=None):
        cli = self.h.load_mod("fetch_official_pages", "fetch-official-pages.py")
        _, op = self.h.make_session(self.req_m, routes)
        out, err = io.StringIO(), io.StringIO()
        when = datetime(2026, 12, 18, 18, 0, tzinfo=UTC)
        kw = {
            "opener": op,
            "clock": lambda: op.now,
            "sleep": op.sleep,
            "now": lambda: when,
        }
        if sources_path is not None:
            kw["sources_path"] = sources_path
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(argv, **kw)
        return code, out.getvalue(), err.getvalue(), op.urls

    def test_sources_file_flag_overrides_default_in_full_and_check_only_runs(self):
        flag_src = self.root / "flag.yaml"
        other_src = self.root / "other.yaml"
        self.write_sources(flag_src, [self.h.mk("flag-one", "https://flag.gov/1", "flag ok")])
        self.write_sources(other_src, [self.h.mk("other-one", "https://other.gov/1", "other ok")])
        routes = {
            "https://flag.gov/1": b"<title>Flag</title><main><p>flag ok</p></main>",
            "https://other.gov/1": b"<title>Other</title><main><p>other ok</p></main>",
        }

        c1, _, e1, u1 = self.run_main(
            [
                "--snapshots-dir",
                str(self.snaps),
                "--output-dir",
                str(self.out),
                "--sources-file",
                str(flag_src),
            ],
            routes,
        )
        self.assertEqual((0, ""), (c1, e1))
        status = json.loads((self.out / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(["flag-one"], list(status))
        self.assertEqual("saved", status["flag-one"]["result"])
        self.assertTrue((self.out / "flag-one.md").is_file())
        self.assertIn("https://flag.gov/1", u1)
        self.assertNotIn("https://other.gov/1", u1)

        c2, o2, e2, u2 = self.run_main(
            ["--check-only", "--sources-file", str(flag_src)],
            routes,
            sources_path=other_src,
        )
        self.assertEqual((0, ""), (c2, e2))
        self.assertEqual(["flag-one: saved"], o2.splitlines())
        self.assertIn("https://flag.gov/1", u2)
        self.assertNotIn("https://other.gov/1", u2)

    def test_missing_sources_file_exits_3(self):
        missing = self.root / "missing.yaml"
        routes = {"https://flag.gov/1": b"<title>Flag</title><main><p>flag ok</p></main>"}

        c1, _, e1, u1 = self.run_main(
            [
                "--snapshots-dir",
                str(self.snaps),
                "--output-dir",
                str(self.out),
                "--sources-file",
                str(missing),
            ],
            routes,
        )
        c2, _, e2, u2 = self.run_main(
            ["--check-only", "--sources-file", str(missing)],
            routes,
        )

        self.assertEqual((3, 3), (c1, c2))
        self.assertEqual(([], []), (u1, u2))
        self.assertFalse(self.out.exists())
        self.assertEqual([], list(self.snaps.iterdir()))
        self.assertIn("missing.yaml", e1)
        self.assertIn("missing.yaml", e2)
