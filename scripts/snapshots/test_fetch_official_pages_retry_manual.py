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


class RetryManualCliTests(unittest.TestCase):
    req_m = H.load_mod("snapshot_requests", "snapshot-requests.py")
    store_m = H.load_mod("snapshot_store", "snapshot-store.py")

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out, self.src = self.root / "s", self.root / "o", self.root / "s.yaml"
        self.snaps.mkdir()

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

    def assert_kept(self, st: dict[str, Any], sid: str, old_b: bytes, why: str) -> None:
        self.assertEqual(old_b, (self.out / f"{sid}.md").read_bytes())
        self.assertEqual(row("manual", "2026-12-05", RUN_DAY, "kept", why), st[sid])

    def test_retry_manual_replaces_named_manual_without_archive_and_copies_rest(self) -> None:
        ecfr_u = "https://www.ecfr.gov/api/versioner/v1/full/{ecfr_date}/title-8.xml"
        arch = "2025-08-27"
        srcs = [
            H.mk("m-ref", "https://m1.gov/p", "ok", refresh="manual", archive_copy=arch),
            H.mk("m-file", "https://m2.gov/p", "ok", archive_copy=arch),
            H.mk("ecfr-8-265-1", "https://www.ecfr.gov/t8", "10", fetch_url=ecfr_u),
            H.mk("other", "https://o.gov/p", "ok", archive_copy=arch),
            H.mk("no-st", "https://n.gov/p", "ok"),
            H.mk("none", "https://z.gov/p", "ok"),
            H.mk("ref", "https://r.org/r", "r", official=False),
        ]
        self.write_src(srcs)
        self.old_snap("m-ref", "manual", "2026-12-05", "old")
        self.old_snap("m-file", "manual", "2026-12-05", "old")
        old_o = self.old_snap("other", "live", "2026-12-01", "old other")
        old_n = self.old_snap("no-st", "archive", arch, "old nost")
        old_st = {"other": row("live", "2026-12-01", "2026-12-02", "saved", "")}
        (self.snaps / "status.json").write_text(json.dumps(old_st), encoding="utf-8")
        rt = {
            **{f"https://{h}/p": OK_H for h in ("m1.gov", "m2.gov", "o.gov")},
            f"{WEB}/20250827id_/https://m1.gov/p": OK_H,
            self.req_m.ECFR_TITLES_URL: (H.FIXTURES / "ecfr-titles.json").read_bytes(),
        }
        code, urls, _ = self.run_cli(["--retry-manual", "m-ref", "m-file"], rt)
        self.assertEqual((0, {"m1.gov", "m2.gov"}), (code, {u.split("/")[2] for u in urls}))
        st = self.status()
        for sid in ("m-ref", "m-file"):
            m, b = self.store_m.read_snapshot(self.out / f"{sid}.md")
            self.assertEqual(("live", RUN_DAY, "ok"), (m["origin"], m["captured_on"], b.strip()))
            self.assertEqual(row("live", RUN_DAY, RUN_DAY, "saved", ""), st[sid])
        self.assertEqual(old_o, (self.out / "other.md").read_bytes())
        self.assertEqual(old_n, (self.out / "no-st.md").read_bytes())
        self.assertFalse((self.out / "none.md").exists() or (self.out / "ref.md").exists())
        self.assertEqual(old_st["other"], st["other"])
        self.assertEqual(row("archive", arch, RUN_DAY, "skipped", "not in this run"), st["no-st"])
        self.assertEqual(row(None, None, RUN_DAY, "skipped", "not in this run"), st["none"])
        self.assertNotIn("ref", st)

    def test_retry_manual_ecfr_manual_fetches_titles_and_saves_live(self) -> None:
        ecfr_u = "https://www.ecfr.gov/api/versioner/v1/full/{ecfr_date}/title-8.xml"
        self.write_src([H.mk("ecfr-8-265-1", "https://www.ecfr.gov/t8", "10", fetch_url=ecfr_u)])
        self.old_snap("ecfr-8-265-1", "manual", "2026-12-05", "old")
        xml_b = (H.FIXTURES / "ecfr-title-8-section-265-1.xml").read_bytes()
        rt = {
            self.req_m.ECFR_TITLES_URL: (H.FIXTURES / "ecfr-titles.json").read_bytes(),
            ecfr_u.replace("{ecfr_date}", "2026-12-22"): xml_b,
        }
        code, urls, _ = self.run_cli(["--retry-manual", "ecfr-8-265-1"], rt)
        meta, _ = self.store_m.read_snapshot(self.out / "ecfr-8-265-1.md")
        got = (code, self.req_m.ECFR_TITLES_URL in urls, meta["origin"], meta["ecfr_date"])
        self.assertEqual((0, True, "live", "2026-12-22"), got)
        self.assertEqual(row("live", RUN_DAY, RUN_DAY, "saved", ""), self.status()["ecfr-8-265-1"])

    def test_retry_manual_failures_keep_old_manual_and_never_request_archive(self) -> None:
        emp = b"<html><head><title>P</title></head><main></main></html>"
        chal = b"<html><head><title>Just a moment...</title></head><main><p>ok</p></main></html>"
        cases = (
            ("f-403", H.http_err("https://a.gov/f-403", 403), "HTTP 403"),
            ("f-phr", BAD_H, "must_contain"),
            ("f-emp", emp, "empty text"),
            ("f-tit", chal, "challenge page: Just a moment..."),
            ("f-shk", OK_H, "shrink"),
        )
        srcs = [H.mk(s, f"https://a.gov/{s}", "ok", archive_copy="2025-08-27") for s, _, _ in cases]
        srcs.append(H.mk("f-new", "https://a.gov/f-new", "ok", refresh="manual"))
        self.write_src(srcs)
        olds = {
            s: self.old_snap(s, "manual", "2026-12-05", "ok " * 99 if s == "f-shk" else "old")
            for s, _, _ in cases
        }
        rt: dict[str, Any] = {f"https://a.gov/{s}": r for s, r, _ in cases}
        rt["https://a.gov/f-new"] = H.http_err("https://a.gov/f-new", 503)
        for s in [*olds, "f-new"]:
            au = f"{WEB}/20250827id_/https://a.gov/{s}"
            fu = f"{WEB}/20250827123456id_/https://a.gov/{s}"
            rt |= {au: H.http_err(au, 302, fu), fu: OK_H}
        code, urls, _ = self.run_cli(["--retry-manual", *olds, "f-new"], rt)
        self.assertEqual((0, False), (code, any("web.archive.org" in u for u in urls)))
        st = self.status()
        for sid, _, why in cases:
            self.assert_kept(st, sid, olds[sid], why)
        self.assertFalse((self.out / "f-new.md").exists())
        self.assertEqual(row(None, None, RUN_DAY, "no-file", "HTTP 503"), st["f-new"])

    def test_retry_manual_with_accept_shrink_lifts_only_shrink_for_named_ids(self) -> None:
        self.write_src([H.mk(s, f"https://a.gov/{s}", "ok") for s in ("r1", "r2", "r3")])
        olds = {s: self.old_snap(s, "manual", "2026-12-05", "ok " * 99) for s in ("r1", "r2", "r3")}
        rt = {"https://a.gov/r1": OK_H, "https://a.gov/r2": OK_H, "https://a.gov/r3": BAD_H}
        argv = ["--retry-manual", "r1", "r2", "r3", "--accept-shrink", "r1", "r3"]
        self.assertEqual(0, self.run_cli(argv, rt)[0])
        st = self.status()
        m1, b1 = self.store_m.read_snapshot(self.out / "r1.md")
        self.assertEqual(("live", RUN_DAY, "ok"), (m1["origin"], m1["captured_on"], b1.strip()))
        self.assertEqual(row("live", RUN_DAY, RUN_DAY, "saved", ""), st["r1"])
        self.assert_kept(st, "r2", olds["r2"], "shrink")
        self.assert_kept(st, "r3", olds["r3"], "must_contain")

    def test_retry_manual_validation_and_flag_conflicts_exit_two(self) -> None:
        ref = H.mk("ref", "https://b.org/r", "r", official=False)
        self.write_src([H.mk("ok", "https://a.gov/ok", "ok"), ref])
        (p := self.root / "ok.html").write_bytes(OK_H)
        so = ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out)]
        rt, m_chk = {"https://a.gov/ok": OK_H}, "--retry-manual cannot be used with --check-only"
        m_ff = "--retry-manual cannot be used with --from-file"
        for bad, msg in (
            (["--check-only", "--retry-manual", "ok"], m_chk),
            ([*so, "--from-file", "ok", str(p), "2026-12-20", "--retry-manual", "ok"], m_ff),
            ([*so, "--retry-manual"], "expected at least one argument"),
        ):
            cli = H.load_mod("fetch_official_pages", "fetch-official-pages.py")
            _, op = H.make_session(self.req_m, rt)
            kw = {"sources_path": self.src, "opener": op, "clock": lambda o=op: o.now}
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
                cli.main(bad, **kw, sleep=op.sleep, now=lambda: RUN_DT)
            self.assertEqual((2, [], False), (ctx.exception.code, op.urls, self.out.exists()))
            self.assertIn(msg, err.getvalue())
        bad_ids = [("missing-id", "unknown source id"), ("ref", "not official")]
        bad_ids += [("", "missing source id"), ("   ", "missing source id")]
        bad_args = [*(["--retry-manual", s] for s, _ in bad_ids), ["--retry-manual", "ok", "ok"]]
        bad_args.append(["--retry-manual", "ok", "--retry-manual", "ok"])
        msgs = [*(m for _, m in bad_ids), "duplicate source id", "duplicate source id"]
        for extra, msg in zip(bad_args, msgs, strict=True):
            code, urls, err_s = self.run_cli(extra, rt)
            self.assertEqual((2, [], False), (code, urls, self.out.exists()))
            self.assertIn(msg, err_s)
