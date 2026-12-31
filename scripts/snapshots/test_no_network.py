import ast
import contextlib
import io
import json
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

DIR = Path(__file__).resolve().parent


class NoNetworkTests(unittest.TestCase):
    def test_file_does_not_import_urlopen_or_socket(self):
        for target in (Path(__file__), DIR / "fetch-official-pages.py"):
            for n in ast.walk(ast.parse(target.read_bytes())):
                if isinstance(n, ast.Import | ast.ImportFrom):
                    mod = f"{n.module}." if getattr(n, "module", None) else ""
                    for a in n.names:
                        self.assertFalse(f"{mod}{a.name}".startswith(("urllib.request", "socket")))

    def test_full_run_never_calls_urlopen_or_socket(self):
        h = SimpleNamespace(
            **runpy.run_path(str(DIR / "test_fetch_official_pages_fetch_url_and_references.py"))
        )
        req_m = h.load_mod("snapshot_requests", "snapshot-requests.py")
        cli = h.load_mod("fetch_official_pages", "fetch-official-pages.py")
        r = Path(self.enterContext(tempfile.TemporaryDirectory()))
        snaps, out, src = r / "s", r / "o", r / "s.yaml"
        snaps.mkdir()
        srcs = [
            h.mk("p", "https://a.gov/p", "ok"),
            h.mk("a", "https://a.gov/a", "ok", archive_copy="2025-08-27"),
            h.mk("m", "https://a.gov/m", "x", refresh="manual"),
            h.mk("r", "https://b.org/r", "x", official=False),
        ]
        src.write_text(json.dumps({"sources": srcs}), encoding="utf-8")
        arch_u = "https://web.archive.org/web/20250827id_/https://a.gov/a"
        arch_f = "https://web.archive.org/web/20250827123456id_/https://a.gov/a"
        routes = {
            "https://a.gov/p": b"<title>P</title><main><p>ok</p></main>",
            "https://a.gov/a": h.http_err("https://a.gov/a", 403),
            arch_u: h.http_err(arch_u, 302, arch_f),
            arch_f: b"<title>A</title><main><p>ok</p></main>",
        }
        _, op = h.make_session(req_m, routes)
        argv = ["--snapshots-dir", str(snaps), "--output-dir", str(out)]
        kw = {"sources_path": src, "opener": op, "clock": lambda: op.now, "sleep": op.sleep}
        out_ff = r / "o_ff"
        page = r / "p.html"
        page.write_bytes(b"<title>P</title><main><p>ok</p></main>")
        ff = ["--from-file", "p", str(page), "2026-12-10"]
        argv_ff = ["--snapshots-dir", str(snaps), "--output-dir", str(out_ff), *ff]
        with (
            patch("urllib.request.urlopen", side_effect=AssertionError("urlopen")) as um,
            patch("socket.socket", side_effect=AssertionError("socket")) as sm,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            c1 = cli.main(argv, **kw)
            c2 = cli.main(["--check-only"], **kw)
            c3 = cli.main(argv_ff, **kw)
        st = json.loads((out / "status.json").read_text(encoding="utf-8"))
        st_ff = json.loads((out_ff / "status.json").read_text(encoding="utf-8"))
        self.assertEqual((0, 0, 0), (c1, c2, c3))
        self.assertEqual(("archive", "manual"), (st["a"]["origin"], st_ff["p"]["origin"]))
        self.assertEqual("2026-12-10", st_ff["p"]["captured_on"])
        self.assertEqual("skipped", st_ff["a"]["result"])
        self.assertFalse(um.called or sm.called)
