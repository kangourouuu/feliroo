import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfoNotFoundError

DIR = Path(__file__).resolve().parent


def doc(body, title="Page"):
    return f"<html><head><title>{title}</title></head><body>{body}</body></html>".encode()


def load_mod(name, filename):
    spec = importlib.util.spec_from_file_location(name, DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class CheckOnlyAndErrorsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = load_mod("_cmd_h1", "test_fetch_official_pages_fetch_url_and_references.py")
        cls.req_m = cls.h.load_mod("snapshot_requests", "snapshot-requests.py")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out, self.src = self.root / "s", self.root / "o", self.root / "s.yaml"
        self.snaps.mkdir()

    def run_cli(self, argv, routes=None, dt=None):
        cli = load_mod("fetch_official_pages", "fetch-official-pages.py")
        _, op = self.h.make_session(self.req_m, routes or {})
        buf, when = io.StringIO(), dt or datetime(2026, 12, 18, 18, 0, tzinfo=UTC)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            kw = {
                "sources_path": self.src,
                "opener": op,
                "clock": lambda: op.now,
                "sleep": op.sleep,
                "now": lambda: when,
            }
            code = cli.main(argv, **kw)
        return code, buf.getvalue(), op.urls

    def test_check_only_skips_manual_exits_one_and_writes_nothing(self):
        mk, store = self.h.mk, self.h.load_mod("snapshot_store", "snapshot-store.py")
        srcs = [
            mk("ok", "https://a.gov/ok", "ok"),
            mk("bad", "https://a.gov/bad", "ok"),
            mk("m1", "https://a.gov/m1", "x", refresh="manual"),
            mk("m2", "https://a.gov/m2", "x"),
            mk("ref-one", "https://b.org/r", "x", official=False),
        ]
        self.src.write_text(json.dumps({"sources": srcs}), encoding="utf-8")
        store.write_snapshot(
            self.snaps / "m2.md", "m2", "manual", "2026-12-01", "https://a.gov/m2", "m.html", "x"
        )
        rt = {
            "https://a.gov/ok": doc("<main><p>ok</p></main>"),
            "https://a.gov/bad": doc("<p>Denied</p>"),
        }
        before = sorted(p.name for p in self.root.iterdir())
        c1, o1, u1 = self.run_cli(["--check-only"], rt)
        self.assertEqual((1, before), (c1, sorted(p.name for p in self.root.iterdir())))
        self.assertEqual(
            [
                "ok: saved",
                "bad: no-file (must_contain)",
                "m1: skipped (refresh: manual)",
                "m2: no-file (missing title)",
            ],
            o1.splitlines(),
        )
        self.assertNotIn("ref-one", o1)
        self.assertFalse(any("m1" in u or "b.org" in u for u in u1))
        store.write_snapshot(
            self.snaps / "bad.md", "bad", "live", "2026-12-01", "https://a.gov/bad", "b.html", "ok"
        )
        c2, o2, u2 = self.run_cli(["--check-only", "--snapshots-dir", str(self.snaps)], rt)
        self.assertEqual(1, c2)
        self.assertEqual(
            [
                "ok: saved",
                "bad: kept (must_contain)",
                "m1: skipped (refresh: manual)",
                "m2: skipped (origin: manual)",
            ],
            o2.splitlines(),
        )
        self.assertFalse(any("m2" in u for u in u2))

    def test_check_only_non_phrase_failures_leave_exit_zero(self):
        mk, fr = self.h.mk, "https://www.federalregister.gov/api/v1/doc.json"
        store = self.h.load_mod("snapshot_store", "snapshot-store.py")
        srcs = [
            mk("ok", "https://a.gov/ok", "ok"),
            mk("s403", "https://a.gov/403", "ok"),
            mk("e", "https://a.gov/e", "ok"),
            mk("fr", "https://a.gov/fr", "ok", fetch_url=fr),
            mk("tg", "https://a.gov/tg", "tmark"),
            mk("sh", "https://a.gov/sh", "ok"),
            mk("slow", "https://slow.gov/p", "ok"),
            mk("rob", "https://rob.gov/p", "ok"),
        ]
        self.src.write_text(json.dumps({"sources": srcs}), encoding="utf-8")
        store.write_snapshot(
            self.snaps / "sh.md",
            "sh",
            "live",
            "2026-12-01",
            "https://a.gov/sh",
            "s.html",
            "ok" * 50,
        )
        rt = {
            "https://a.gov/ok": doc("<main><p>ok</p></main>"),
            "https://a.gov/403": self.h.http_err("https://a.gov/403", 403),
            "https://a.gov/e": doc("", "Empty"),
            fr: doc("<p>x</p>"),
            "https://a.gov/tg": doc("<main><p>tmark</p></main>"),
            "https://a.gov/sh": doc("<main><p>ok</p></main>"),
            "https://slow.gov/robots.txt": b"User-agent: *\nCrawl-delay: 61\n",
            "https://rob.gov/robots.txt": self.h.http_err("https://rob.gov/robots.txt", 503),
        }
        run_m = self.h.load_mod("snapshot_run", "snapshot-run.py")
        real_chk = run_m._checks.check_text
        with patch.object(
            run_m._checks,
            "check_text",
            side_effect=lambda t, o, p: "missing title" if p == "tmark" else real_chk(t, o, p),
        ):
            code, out, urls = self.run_cli(["--check-only", "--snapshots-dir", str(self.snaps)], rt)
        self.assertEqual(0, code)
        self.assertNotIn("https://slow.gov/p", urls)
        self.assertEqual(
            [
                "ok: saved",
                "s403: no-file (HTTP 403)",
                "e: no-file (empty text)",
                "fr: no-file (error: JSONDecodeError: Expecting value: line 1 column 1 (char 0))",
                "tg: no-file (missing title)",
                "sh: kept (shrink)",
                "slow: no-file (Crawl-delay of 61 seconds is longer than 60)",
                "rob: no-file (HTTP 503)",
            ],
            out.splitlines(),
        )

    def test_missing_packages_tz_unreadable_sources_and_write_error_exit_three(self):
        self.src.write_text(
            json.dumps({"sources": [self.h.mk("s1", "https://a.gov/1", "ok")]}), encoding="utf-8"
        )
        pkgs = ("yaml", "markdownify", "bs4", "pdfplumber", "snapshot_run")
        tz_err = patch("zoneinfo.ZoneInfo", side_effect=ZoneInfoNotFoundError("no tz"))
        for ctx in (*[patch.dict(sys.modules, {p: None}) for p in pkgs], tz_err):
            with ctx:
                cli = load_mod("fetch_official_pages", "fetch-official-pages.py")
                _, op = self.h.make_session(self.req_m, {"https://a.gov/1": doc("<p>ok</p>")})
                with contextlib.redirect_stderr(io.StringIO()):
                    c1 = cli.main(["--check-only"], sources_path=self.src, opener=op)
                    c2 = cli.main(
                        ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out)],
                        sources_path=self.src,
                        opener=op,
                    )
                self.assertEqual((3, 3, []), (c1, c2, op.urls))
        miss, cli = (
            self.root / "missing.yaml",
            load_mod("fetch_official_pages", "fetch-official-pages.py"),
        )
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(
                (3, 3),
                (
                    cli.main(["--check-only"], sources_path=miss),
                    cli.main(
                        ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out)],
                        sources_path=miss,
                    ),
                ),
            )
        out_m = self.h.load_mod("snapshot_output", "snapshot-output.py")
        with patch.object(out_m._store, "atomic_write_bytes", side_effect=OSError("disk full")):
            c3, _, _ = self.run_cli(
                ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out)],
                {"https://a.gov/1": doc("<main><p>ok</p></main>")},
            )
        self.assertEqual((3, False), (c3, (self.out / "status.json").exists()))
