import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DIR, WEB = Path(__file__).resolve().parent, "https://web.archive.org/web"
OK_H = b"<html><head><title>P</title></head><body><main><p>ok</p></main></body></html>"
BAD_H = b"<html><head><title>P</title></head><body><main><p>wrong</p></main></body></html>"


def load_mod(name: str, filename: str) -> Any:
    spec: Any = importlib.util.spec_from_file_location(name, DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class ArchiveCheckOnlyTests(unittest.TestCase):
    h: Any
    req_m: Any
    store_m: Any

    @classmethod
    def setUpClass(cls) -> None:
        cls.h = load_mod("_arch_co_h", "test_fetch_official_pages_fetch_url_and_references.py")
        cls.req_m = load_mod("snapshot_requests", "snapshot-requests.py")
        cls.store_m = load_mod("snapshot_store", "snapshot-store.py")

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out, self.src = self.root / "s", self.root / "o", self.root / "s.yaml"
        self.snaps.mkdir()

    def run_cli(self, argv: list[str], routes: dict[str, Any]) -> tuple[int, list[str], list[str]]:
        cli = load_mod("fetch_official_pages", "fetch-official-pages.py")
        _, op = self.h.make_session(self.req_m, routes)
        buf, when = io.StringIO(), datetime(2026, 12, 18, 18, 0, tzinfo=UTC)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            kw = {"sources_path": self.src, "opener": op, "clock": lambda: op.now}
            code = cli.main(argv, **kw, sleep=op.sleep, now=lambda: when)
        return code, buf.getvalue().splitlines(), op.urls

    def test_check_only_live_failure_with_passing_archive_and_cli_shrink(self) -> None:
        h, u_sh = self.h, "https://a.gov/sh"
        srcs = [
            h.mk("a1", "https://a.gov/1", "ok", archive_copy="2025-08-27"),
            h.mk("a2", "https://a.gov/2", "ok", archive_copy="2025-08-27"),
            h.mk("sh", u_sh, "ok", archive_copy="2025-08-27"),
        ]
        self.src.write_text(json.dumps({"sources": srcs}), encoding="utf-8")
        self.store_m.write_snapshot(
            self.snaps / "sh.md", "sh", "live", "2026-12-01", u_sh, u_sh, "ok " * 100
        )
        old_b = (self.snaps / "sh.md").read_bytes()
        u1, f1 = f"{WEB}/20250827id_/https://a.gov/1", f"{WEB}/20250827123456id_/https://a.gov/1"
        u2 = f"{WEB}/20250827id_/https://a.gov/2"
        rt = {
            "https://a.gov/1": BAD_H,
            u1: h.http_err(u1, 302, f1),
            f1: OK_H,
            "https://a.gov/2": BAD_H,
            u2: h.http_err(u2, 503),
            u_sh: OK_H,
        }
        before = sorted(p.name for p in self.root.iterdir())
        code, lines, urls = self.run_cli(["--check-only", "--snapshots-dir", str(self.snaps)], rt)
        self.assertEqual((0, before), (code, sorted(p.name for p in self.root.iterdir())))
        self.assertEqual(["a1: saved", "a2: no-file (HTTP 503)", "sh: kept (shrink)"], lines)
        self.assertNotIn(f"{WEB}/20250827id_/{u_sh}", urls)
        c2, _, u_cli = self.run_cli(
            ["--snapshots-dir", str(self.snaps), "--output-dir", str(self.out)], rt
        )
        st = json.loads((self.out / "status.json").read_text(encoding="utf-8"))
        self.assertEqual((0, old_b), (c2, (self.out / "sh.md").read_bytes()))
        self.assertEqual(("kept", "shrink"), (st["sh"]["result"], st["sh"]["reason"]))
        self.assertNotIn(f"{WEB}/20250827id_/{u_sh}", u_cli)

    def test_check_only_exits_one_only_when_last_attempt_fails_must_contain(self) -> None:
        h = self.h
        srcs = [
            h.mk("p1", "https://a.gov/p1", "ok", archive_copy="2025-08-27"),
            h.mk("p2", "https://a.gov/p2", "ok", archive_copy="2025-08-27"),
        ]
        self.src.write_text(json.dumps({"sources": srcs}), encoding="utf-8")
        u1, f1 = f"{WEB}/20250827id_/https://a.gov/p1", f"{WEB}/20250827123456id_/https://a.gov/p1"
        u2, f2 = f"{WEB}/20250827id_/https://a.gov/p2", f"{WEB}/20250827123456id_/https://a.gov/p2"
        rt = {
            "https://a.gov/p1": h.http_err("https://a.gov/p1", 403),
            u1: h.http_err(u1, 302, f1),
            f1: BAD_H,
            "https://a.gov/p2": BAD_H,
            u2: h.http_err(u2, 302, f2),
            f2: OK_H,
        }
        before = sorted(p.name for p in self.root.iterdir())
        code, lines, _ = self.run_cli(["--check-only"], rt)
        self.assertEqual((1, before), (code, sorted(p.name for p in self.root.iterdir())))
        self.assertEqual(["p1: no-file (must_contain)", "p2: saved"], lines)
