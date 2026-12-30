import contextlib
import io
import json
import runpy
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar
from unittest.mock import patch

DIR = Path(__file__).resolve().parent
H = SimpleNamespace(
    **runpy.run_path(str(DIR / "test_fetch_official_pages_fetch_url_and_references.py"))
)
KEYS = ("origin", "captured_on", "last_checked", "result", "reason")
RUN_DT, RUN_DAY = datetime(2026, 12, 30, 18, 0, tzinfo=UTC), "2026-12-30"


def doc(title: str, body: str) -> bytes:
    return f"<html><head><title>{title}</title></head><main>{body}</main></html>".encode()


def row(*vals: object) -> dict[str, object]:
    return dict(zip(KEYS, vals, strict=True))


class ScopeAndManualCliTests(unittest.TestCase):
    req_m = H.load_mod("snapshot_requests", "snapshot-requests.py")
    store_m = H.load_mod("snapshot_store", "snapshot-store.py")
    by_id: ClassVar[dict[str, dict[str, Any]]] = {
        s["id"]: s
        for s in H.load_mod("snapshot_sources", "snapshot-sources.py").load_sources(H.SOURCES_YAML)
    }

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out, self.src = self.root / "s", self.root / "o", self.root / "s.yaml"
        self.pages = self.root / "pages"
        self.snaps.mkdir()
        self.pages.mkdir()

    def write_src(self, srcs: list[dict[str, object]]) -> None:
        self.src.write_text(json.dumps({"sources": srcs}, default=str), encoding="utf-8")

    def page(self, name: str, data: bytes) -> Path:
        (p := self.pages / name).write_bytes(data)
        return p

    def old_snap(self, sid: str, origin: str, day: str, body: str) -> bytes:
        u, p = f"https://example.gov/{sid}", self.snaps / f"{sid}.md"
        self.store_m.write_snapshot(p, sid, origin, day, u, u, body)
        return p.read_bytes()

    def run_cli(self, extra: list[str]) -> tuple[int, list[str]]:
        cli = H.load_mod("fetch_official_pages", "fetch-official-pages.py")
        _, op = H.make_session(self.req_m, {})
        argv = ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out), *extra]
        kw = {"sources_path": self.src, "opener": op, "clock": lambda: op.now, "sleep": op.sleep}
        with (
            patch("urllib.request.urlopen", side_effect=AssertionError("urlopen")) as um,
            patch("socket.socket", side_effect=AssertionError("socket")) as sm,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            code = cli.main(argv, **kw, now=lambda: RUN_DT)
        self.assertFalse(um.called or sm.called)
        return code, op.urls

    def status(self) -> dict[str, dict[str, object]]:
        return json.loads((self.out / "status.json").read_text(encoding="utf-8"))

    def test_from_file_saves_browser_fixtures_and_pdf_as_manual_without_requests(self) -> None:
        fr_id, ec_id, pdf_id = (
            "fr-public-charge-2026",
            "ecfr-8-265-1",
            "coveredca-benefits-table-2027",
        )
        self.write_src([self.by_id[fr_id], self.by_id[ec_id], self.by_id[pdf_id]])
        fr_fn = "fr-public-charge-2026-browser-page.html"
        ec_fn = "ecfr-8-265-1-browser-page.html"
        fr_p = self.page(fr_fn, (H.FIXTURES / fr_fn).read_bytes())
        ec_p = self.page(ec_fn, (H.FIXTURES / ec_fn).read_bytes())
        pdf_raw = (H.FIXTURES / "price-table-2027-drug-tiers.pdf").read_bytes()
        pdf_p = self.page("guide.bin", pdf_raw)
        f1 = ["--from-file", fr_id, str(fr_p), "2026-12-30"]
        f2 = ["--from-file", ec_id, str(ec_p), "2026-12-30"]
        f3 = ["--from-file", pdf_id, str(pdf_p), "2026-12-10"]
        self.assertEqual((0, []), self.run_cli([*f1, *f2, *f3]))
        fm, fb = self.store_m.read_snapshot(self.out / f"{fr_id}.md")
        em, eb = self.store_m.read_snapshot(self.out / f"{ec_id}.md")
        pm, pb = self.store_m.read_snapshot(self.out / f"{pdf_id}.md")
        self.assertEqual(
            ("manual", "2026-12-30", fr_fn, False),
            (fm["origin"], fm["captured_on"], fm["fetched_url"], "ecfr_date" in fm),
        )
        self.assertIn("Public Charge Ground of Inadmissibility", fb)
        self.assertNotIn("body_html_url", fb)
        self.assertEqual(
            ("manual", "2026-12-30", ec_fn, False),
            (em["origin"], em["captured_on"], em["fetched_url"], "ecfr_date" in em),
        )
        self.assertIn("within 10 days of such change", eb)
        self.assertEqual(
            ("manual", "2026-12-10", "guide.bin", False),
            (pm["origin"], pm["captured_on"], pm["fetched_url"], "ecfr_date" in pm),
        )
        self.assertIn("Patient-Centered Benefit Designs", pb)
        st = self.status()
        self.assertEqual(row("manual", "2026-12-30", RUN_DAY, "saved", ""), st[fr_id])
        self.assertEqual(row("manual", "2026-12-30", RUN_DAY, "saved", ""), st[ec_id])
        self.assertEqual(row("manual", "2026-12-10", RUN_DAY, "saved", ""), st[pdf_id])

    def test_from_file_scope_copies_other_files_and_handles_missing_old_status(self) -> None:
        srcs = [H.mk(s, f"https://example.gov/{s}", s) for s in ("a", "b", "c", "d", "e", "f")]
        self.write_src([*srcs, H.mk("g-ref", "https://example.org/g", "g", official=False)])
        old_c = self.old_snap("c", "live", "2026-12-01", "old c\n")
        old_d = self.old_snap("d", "archive", "2025-08-27", "old d\n")
        old_st = {
            "c": row("live", "2026-12-01", "2026-12-02", "saved", ""),
            "f": row(None, None, "2026-12-02", "no-file", "HTTP 403"),
        }
        (self.snaps / "status.json").write_text(json.dumps(old_st), encoding="utf-8")
        pa = self.page("a.html", doc("A", "<p>a</p>"))
        pb = self.page("b.html", doc("B", "<p>b</p>"))
        f1 = ["--from-file", "a", str(pa), "2026-12-10"]
        f2 = ["--from-file", "b", str(pb), "2026-12-11"]
        self.assertEqual((0, []), self.run_cli([*f1, *f2]))
        self.assertEqual(old_c, (self.out / "c.md").read_bytes())
        self.assertEqual(old_d, (self.out / "d.md").read_bytes())
        self.assertFalse((self.out / "e.md").exists() or (self.out / "g-ref.md").exists())
        st = self.status()
        self.assertNotIn("g-ref", st)
        self.assertEqual((old_st["c"], old_st["f"]), (st["c"], st["f"]))
        want_d = row("archive", "2025-08-27", RUN_DAY, "skipped", "not in this run")
        self.assertEqual(want_d, st["d"])
        self.assertEqual(row(None, None, RUN_DAY, "skipped", "not in this run"), st["e"])

    def test_from_file_validation_errors_and_check_only_exit_two_without_writing(self) -> None:
        ref = H.mk("ref", "https://example.org/r", "r", official=False)
        self.write_src([H.mk("ok", "https://example.gov/ok", "ok"), ref])
        g = str(self.page("g.html", doc("OK", "<p>ok</p>")))
        for bad in (
            ["--check-only", "--from-file", "ok", g, "2026-12-10"],
            ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out), "--from-file"],
        ):
            cli = H.load_mod("fetch_official_pages", "fetch-official-pages.py")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
                cli.main(bad, sources_path=self.src)
            self.assertEqual((2, False), (ctx.exception.code, self.out.exists()))
        for extra in (
            ["--from-file", "ok", g, ""],
            ["--from-file", "ok", g, "2026/12/10"],
            ["--from-file", "ok", g, "2026-12-31"],
            ["--from-file", "missing-id", g, "2026-12-10"],
            ["--from-file", "ref", g, "2026-12-10"],
            ["--from-file", "ok", g, "2026-12-10", "--from-file", "ok", g, "2026-12-11"],
            ["--from-file", "ok", str(self.pages / "none.html"), "2026-12-10"],
            ["--from-file", "ok", str(self.pages), "2026-12-10"],
        ):
            with self.subTest(extra=extra):
                self.assertEqual((2, [], False), (*self.run_cli(extra), self.out.exists()))
