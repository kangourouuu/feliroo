import contextlib
import io
import json
import runpy
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

DIR = Path(__file__).resolve().parent
H = SimpleNamespace(
    **runpy.run_path(str(DIR / "test_fetch_official_pages_fetch_url_and_references.py"))
)
WEB = "https://web.archive.org/web"
KEYS = ("origin", "captured_on", "last_checked", "result", "reason")
RUN_DT, RUN_DAY = datetime(2026, 12, 30, 18, 0, tzinfo=UTC), "2026-12-30"
OK_H = b"<html><head><title>P</title></head><main><p>ok</p></main></html>"
BAD_H = b"<html><head><title>P</title></head><main><p>wrong</p></main></html>"


def row(*vals: object) -> dict[str, object]:
    return dict(zip(KEYS, vals, strict=True))


class AcceptShrinkCliTests(unittest.TestCase):
    req_m = H.load_mod("snapshot_requests", "snapshot-requests.py")
    store_m = H.load_mod("snapshot_store", "snapshot-store.py")

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out, self.src = self.root / "s", self.root / "o", self.root / "s.yaml"
        self.pages = self.root / "pages"
        self.snaps.mkdir()
        self.pages.mkdir()

    def write_src(self, srcs: list[dict[str, object]]) -> None:
        self.src.write_text(json.dumps({"sources": srcs}, default=str), encoding="utf-8")

    def old_snap(self, sid: str, origin: str, day: str, body: str) -> bytes:
        u, p = f"https://a.gov/{sid}", self.snaps / f"{sid}.md"
        self.store_m.write_snapshot(p, sid, origin, day, u, u, body)
        return p.read_bytes()

    def run_cli(
        self, extra: list[str], routes: dict[str, Any] | None = None
    ) -> tuple[int, list[str], str]:
        cli = H.load_mod("fetch_official_pages", "fetch-official-pages.py")
        _, op = H.make_session(self.req_m, routes or {})
        argv = ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out), *extra]
        kw = {"sources_path": self.src, "opener": op, "clock": lambda: op.now, "sleep": op.sleep}
        err = io.StringIO()
        with (
            patch("urllib.request.urlopen", side_effect=AssertionError("urlopen")) as um,
            patch("socket.socket", side_effect=AssertionError("socket")) as sm,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(err),
        ):
            code = cli.main(argv, **kw, now=lambda: RUN_DT)
        self.assertFalse(um.called or sm.called)
        return code, op.urls, err.getvalue()

    def status(self) -> dict[str, dict[str, object]]:
        return json.loads((self.out / "status.json").read_text(encoding="utf-8"))

    def assert_kept(
        self, st: dict[str, Any], sid: str, old_b: bytes, orig: str, day: str, why: str
    ) -> None:
        self.assertEqual(old_b, (self.out / f"{sid}.md").read_bytes())
        self.assertEqual(row(orig, day, RUN_DAY, "kept", why), st[sid])

    def test_live_accept_shrink_saves_named_keeps_unnamed_and_rejects_checks(self) -> None:
        srcs = [
            H.mk("s1", "https://a.gov/s1", "ok", archive_copy="2025-08-27"),
            H.mk("s2", "https://a.gov/s2", "ok", archive_copy="2025-08-27"),
            H.mk("s3", "https://a.gov/s3", "ok"),
            H.mk("s4", "https://a.gov/s4", "ok"),
        ]
        self.write_src(srcs)
        olds = {
            s: self.old_snap(s, "live", "2026-12-01", "ok " * 100) for s in ("s1", "s2", "s3", "s4")
        }
        emp = b"<html><head><title>P</title></head><main></main></html>"
        rt = {
            "https://a.gov/s1": OK_H,
            "https://a.gov/s2": OK_H,
            "https://a.gov/s3": BAD_H,
            "https://a.gov/s4": emp,
        }
        code, urls, _ = self.run_cli(["--accept-shrink", "s1", "s3", "s4"], rt)
        self.assertEqual(0, code)
        self.assertFalse(any("web.archive.org" in u for u in urls))
        st = self.status()
        m1, b1 = self.store_m.read_snapshot(self.out / "s1.md")
        self.assertEqual(("live", "ok"), (m1["origin"], b1.strip()))
        self.assertEqual(row("live", RUN_DAY, RUN_DAY, "saved", ""), st["s1"])
        for sid, why in (("s2", "shrink"), ("s3", "must_contain"), ("s4", "empty text")):
            self.assert_kept(st, sid, olds[sid], "live", "2026-12-01", why)

    def test_from_file_accept_shrink_saves_named_keeps_unnamed_and_rejects(self) -> None:
        self.write_src([H.mk(s, f"https://a.gov/{s}", "ok") for s in ("m1", "m2", "m3")])
        olds = {s: self.old_snap(s, "live", "2026-12-01", "ok " * 100) for s in ("m1", "m2", "m3")}
        argv = ["--accept-shrink", "m1", "m3"]
        for sid, raw in (("m1", OK_H), ("m2", OK_H), ("m3", BAD_H)):
            (p := self.pages / f"{sid}.html").write_bytes(raw)
            argv.extend(["--from-file", sid, str(p), "2026-12-20"])
        code, urls, _ = self.run_cli(argv)
        self.assertEqual((0, []), (code, urls))
        st = self.status()
        mm, bm = self.store_m.read_snapshot(self.out / "m1.md")
        got = (mm["origin"], mm["captured_on"], bm.strip())
        self.assertEqual(("manual", "2026-12-20", "ok"), got)
        self.assertEqual(row("manual", "2026-12-20", RUN_DAY, "saved", ""), st["m1"])
        self.assert_kept(st, "m2", olds["m2"], "live", "2026-12-01", "shrink")
        self.assert_kept(st, "m3", olds["m3"], "live", "2026-12-01", "must_contain")

    def test_archive_accept_shrink_saves_named_keeps_unnamed_and_rejects(self) -> None:
        srcs = [
            H.mk(s, f"https://a.gov/{s}", "ok", archive_copy="2025-08-27")
            for s in ("a1", "a2", "a3")
        ]
        self.write_src(srcs)
        olds = {
            s: self.old_snap(s, "archive", "2025-08-27", "ok " * 100) for s in ("a1", "a2", "a3")
        }
        rt: dict[str, Any] = {}
        final_urls = {}
        for s, body in (("a1", OK_H), ("a2", OK_H), ("a3", BAD_H)):
            lu = f"https://a.gov/{s}"
            au, fu = f"{WEB}/20250827id_/{lu}", f"{WEB}/20250827123456id_/{lu}"
            rt |= {lu: H.http_err(lu, 403), au: H.http_err(au, 302, fu), fu: body}
            final_urls[s] = fu
        code, _, _ = self.run_cli(["--accept-shrink", "a1", "a3"], rt)
        self.assertEqual(0, code)
        st = self.status()
        ma, ba = self.store_m.read_snapshot(self.out / "a1.md")
        got = (ma["origin"], ma["fetched_url"], ba.strip())
        self.assertEqual(("archive", final_urls["a1"], "ok"), got)
        self.assertEqual(row("archive", "2025-08-27", RUN_DAY, "saved", ""), st["a1"])
        self.assert_kept(st, "a2", olds["a2"], "archive", "2025-08-27", "shrink")
        self.assert_kept(st, "a3", olds["a3"], "archive", "2025-08-27", "must_contain")

    def test_invalid_accept_shrink_and_check_only_exit_two_without_request_or_write(self) -> None:
        ref = H.mk("ref", "https://b.org/r", "r", official=False)
        self.write_src([H.mk("ok", "https://a.gov/ok", "ok"), ref])
        (p := self.pages / "ok.html").write_bytes(OK_H)
        rt = {"https://a.gov/ok": OK_H}
        snaps_out = ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out)]
        bad_cli = (
            (["--check-only", "--accept-shrink", "ok"], "--accept-shrink cannot be used"),
            ([*snaps_out, "--accept-shrink"], "expected at least one argument"),
        )
        for bad, msg in bad_cli:
            cli = H.load_mod("fetch_official_pages", "fetch-official-pages.py")
            _, op = H.make_session(self.req_m, rt)
            kw = {
                "sources_path": self.src,
                "opener": op,
                "clock": lambda o=op: o.now,
                "sleep": op.sleep,
            }
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
                cli.main(bad, **kw, now=lambda: RUN_DT)
            self.assertEqual((2, [], False), (ctx.exception.code, op.urls, self.out.exists()))
            self.assertIn(msg, err.getvalue())
        cases = (
            (["--accept-shrink", "missing-id"], "unknown source id"),
            (["--accept-shrink", "ref"], "not official"),
            (["--accept-shrink", "ok", "ok"], "duplicate source id"),
            (["--accept-shrink", "ok", "--accept-shrink", "ok"], "duplicate source id"),
            (["--accept-shrink", ""], "missing source id"),
            (["--accept-shrink", "   "], "missing source id"),
            (
                ["--from-file", "ok", str(p), "2026-12-20", "--accept-shrink", "missing-id"],
                "unknown source id",
            ),
        )
        for extra, msg in cases:
            with self.subTest(extra=extra):
                code, urls, err_s = self.run_cli(extra, rt)
                self.assertEqual((2, [], False), (code, urls, self.out.exists()))
                self.assertIn(msg, err_s)
