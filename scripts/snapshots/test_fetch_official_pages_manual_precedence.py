import contextlib
import io
import json
import runpy
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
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


class ManualPrecedenceCliTests(unittest.TestCase):
    req_m = H.load_mod("snapshot_requests", "snapshot-requests.py")
    store_m = H.load_mod("snapshot_store", "snapshot-store.py")

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out, self.src = self.root / "s", self.root / "o", self.root / "s.yaml"
        self.pages = self.root / "pages"
        self.snaps.mkdir()
        self.pages.mkdir()

    def old_snap(self, sid: str, origin: str, day: str, body: str, fetched: str = "") -> bytes:
        u, p = f"https://example.gov/{sid}", self.snaps / f"{sid}.md"
        self.store_m.write_snapshot(p, sid, origin, day, u, fetched or u, body)
        return p.read_bytes()

    def test_from_file_replaces_old_files_and_failed_checks_keep_old_file(self) -> None:
        ids = ("r-live", "r-arch", "r-man", "f-phr", "f-shk", "f-emp", "f-not", "f-chl")
        srcs = [H.mk(sid, f"https://example.gov/{sid}", "ok") for sid in ids]
        self.src.write_text(json.dumps({"sources": srcs}), encoding="utf-8")
        self.old_snap("r-live", "live", "2026-12-01", "ok", fetched="rl.html")
        self.old_snap("r-arch", "archive", "2025-08-27", "old")
        self.old_snap("r-man", "manual", "2026-12-01", "old", fetched="old.html")
        olds = {
            "f-phr": self.old_snap("f-phr", "live", "2026-12-01", "ok"),
            "f-shk": self.old_snap("f-shk", "live", "2026-12-01", "ok " * 100),
            "f-emp": self.old_snap("f-emp", "archive", "2025-08-27", "ok"),
            "f-chl": self.old_snap("f-chl", "manual", "2026-12-01", "ok"),
        }
        pages = {
            "r-live": ("rl.html", doc("L", "<p>ok</p>")),
            "r-arch": ("ra.html", doc("A", "<p>ok</p>")),
            "r-man": ("rm.html", doc("M", "<p>ok</p>")),
            "f-phr": ("fp.html", doc("P", "<p>wrong</p>")),
            "f-shk": ("fs.html", doc("S", "<p>ok</p>")),
            "f-emp": ("fe.html", doc("E", "<script>x</script>  ")),
            "f-not": ("fn.html", b"<main><p>ok</p></main>"),
            "f-chl": ("fc.html", doc("Just a moment...", "<p>ok</p>")),
        }
        argv = ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out)]
        for sid, (fn, raw) in pages.items():
            (p := self.pages / fn).write_bytes(raw)
            argv.extend(["--from-file", sid, str(p), "2026-12-20"])
        cli = H.load_mod("fetch_official_pages", "fetch-official-pages.py")
        _, op = H.make_session(self.req_m, {})
        kw = {"sources_path": self.src, "opener": op, "clock": lambda: op.now, "sleep": op.sleep}
        with (
            patch("urllib.request.urlopen", side_effect=AssertionError("urlopen")) as um,
            patch("socket.socket", side_effect=AssertionError("socket")) as sm,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            code = cli.main(argv, **kw, now=lambda: RUN_DT)
        self.assertEqual((0, [], False), (code, op.urls, um.called or sm.called))
        st = json.loads((self.out / "status.json").read_text(encoding="utf-8"))
        for sid, fn in (("r-live", "rl.html"), ("r-arch", "ra.html"), ("r-man", "rm.html")):
            m, _ = self.store_m.read_snapshot(self.out / f"{sid}.md")
            got = (m["origin"], m["captured_on"], m["fetched_url"])
            self.assertEqual(("manual", "2026-12-20", fn), got)
            self.assertEqual(row("manual", "2026-12-20", RUN_DAY, "saved", ""), st[sid])
        fail_cases = (
            ("f-phr", "must_contain"),
            ("f-shk", "shrink"),
            ("f-emp", "empty text"),
            ("f-chl", "challenge page: Just a moment..."),
        )
        for sid, why in fail_cases:
            self.assertEqual(olds[sid], (self.out / f"{sid}.md").read_bytes())
            self.assertEqual(("kept", why), (st[sid]["result"], st[sid]["reason"]))
        self.assertFalse((self.out / "f-not.md").exists())
        self.assertEqual("no-file", st["f-not"]["result"])
        self.assertEqual("missing title", st["f-not"]["reason"])
