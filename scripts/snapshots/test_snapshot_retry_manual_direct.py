import json
import runpy
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

DIR = Path(__file__).resolve().parent
H = SimpleNamespace(
    **runpy.run_path(str(DIR / "test_fetch_official_pages_fetch_url_and_references.py"))
)
ARCH_DAY, RUN_DAY = date(2025, 8, 27), date(2026, 12, 18)
WEB = "https://web.archive.org/web"
OK_H = b"<html><head><title>P</title></head><main><p>ok</p></main></html>"


class DirectRetryManualTests(unittest.TestCase):
    req_m = H.load_mod("snapshot_requests", "snapshot-requests.py")
    run_m = H.load_mod("snapshot_run", "snapshot-run.py")
    out_m = H.load_mod("snapshot_output", "snapshot-output.py")
    store_m = out_m._store

    def setUp(self) -> None:
        self.enterContext(patch("urllib.request.urlopen", side_effect=AssertionError("urlopen")))
        self.enterContext(patch("socket.socket", side_effect=AssertionError("socket")))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.snaps, self.out = self.root / "s", self.root / "o"
        self.snaps.mkdir()

    def run_one(
        self,
        src: dict[str, Any],
        routes: dict[str, Any],
        old: str | None = "old",
        **kw: Any,
    ) -> tuple[Any, list[str]]:
        sess, op = H.make_session(self.req_m, routes)
        out = self.run_m.fetch_source_outcome(sess, src, None, None, old, RUN_DAY, **kw)
        return out, op.urls

    def test_unnamed_source_with_non_empty_retry_ids_stays_non_retry(self) -> None:
        man_src = H.mk("m1", "https://a.gov/m1", "ok", refresh="manual")
        sk, urls = self.run_one(man_src, {"https://a.gov/m1": OK_H}, retry_manual_ids={"other"})
        self.assertEqual([], urls)
        self.assertEqual(
            ("skipped", "refresh: manual", None, None, RUN_DAY, None, None, False),
            (
                sk.result,
                sk.reason,
                sk.origin,
                sk.captured_on,
                sk.last_checked,
                sk.text,
                sk.fetched_url,
                sk.replace_manual,
            ),
        )
        u = "https://a.gov/a1"
        au, fu = f"{WEB}/20250827id_/{u}", f"{WEB}/20250827123456id_/{u}"
        arch_src = H.mk("a1", u, "ok", archive_copy="2025-08-27")
        rt = {u: H.http_err(u, 403), au: H.http_err(au, 302, fu), fu: OK_H}
        ao, arch_urls = self.run_one(arch_src, rt, retry_manual_ids={"other"})
        self.assertIn(au, arch_urls)
        self.assertEqual(
            ("saved", "archive", ARCH_DAY, fu, False),
            (ao.result, ao.origin, ao.captured_on, ao.fetched_url, ao.replace_manual),
        )

    def test_non_retry_live_save_keeps_manual_file_and_named_retry_replaces(self) -> None:
        s_keep = H.mk("k1", "https://a.gov/k1", "ok")
        s_retry = H.mk("r1", "https://a.gov/r1", "ok", refresh="manual")
        for sid in ("k1", "r1"):
            u = f"https://a.gov/{sid}"
            self.store_m.write_snapshot(
                self.snaps / f"{sid}.md", sid, "manual", "2026-12-05", u, u, "old"
            )
        old_keep = (self.snaps / "k1.md").read_bytes()
        o_keep, _ = self.run_one(s_keep, {"https://a.gov/k1": OK_H})
        o_un, _ = self.run_one(s_keep, {"https://a.gov/k1": OK_H}, retry_manual_ids={"other"})
        o_retry, _ = self.run_one(s_retry, {"https://a.gov/r1": OK_H}, retry_manual_ids={"r1"})
        self.assertEqual(
            ("saved", "live", False), (o_keep.result, o_keep.origin, o_keep.replace_manual)
        )
        self.assertEqual(("saved", "live", False), (o_un.result, o_un.origin, o_un.replace_manual))
        self.assertEqual(
            ("saved", "live", True), (o_retry.result, o_retry.origin, o_retry.replace_manual)
        )
        self.out_m.write_output(self.out, self.snaps, [s_keep, s_retry], [o_keep, o_retry], RUN_DAY)
        self.assertEqual(old_keep, (self.out / "k1.md").read_bytes())
        st = json.loads((self.out / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(
            {
                "origin": "manual",
                "captured_on": "2026-12-05",
                "last_checked": "2026-12-18",
                "result": "kept",
                "reason": "manual file kept",
            },
            st["k1"],
        )
        meta, body = self.store_m.read_snapshot(self.out / "r1.md")
        self.assertEqual(
            ("live", "2026-12-18", "ok"), (meta["origin"], meta["captured_on"], body.strip())
        )
        self.assertEqual(
            ("live", "saved", ""), (st["r1"]["origin"], st["r1"]["result"], st["r1"]["reason"])
        )
