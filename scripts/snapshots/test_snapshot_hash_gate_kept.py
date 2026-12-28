import json
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

S = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().with_name("snapshot-hash-test-support.py")))
)
HashGateCase: Any = S.HashGateCase


class KeptSnapshotTests(HashGateCase):
    def test_failed_fetch_copies_old_snapshot_and_keeps_front_matter(self) -> None:
        sid = "kept-live"
        old = self.write_old(sid, "kept body\n")
        got = self.run_write([self.src(sid)], {sid: S.outcome(sid, "kept", "HTTP 503")})
        meta, _ = self.read_out(sid)
        self.assertEqual(
            (old, sid, S.entry("live", S.PRIOR_DAY, S.RUN_DAY, "kept", "HTTP 503")),
            (self.out_bytes(sid), meta["id"], got[sid]),
        )

    def test_failed_fetch_without_old_snapshot_writes_no_file(self) -> None:
        sid = "never-saved"
        got = self.run_write([self.src(sid)], {sid: S.outcome(sid, "no-file", "HTTP 403")})
        names = sorted(p.name for p in self.output.iterdir())
        self.assertEqual(
            (["status.json"], S.entry(None, None, S.RUN_DAY, "no-file", "HTTP 403")),
            (names, got[sid]),
        )

    def test_no_file_with_old_snapshot_is_kept_with_old_status_entry(self) -> None:
        sid = "gone-fetch"
        old = self.write_old(sid, "archived body\n", origin="archive", day="2025-08-27")
        status = {sid: S.entry("archive", "2025-08-27", S.PRIOR_DAY, "saved", "")}
        (self.snaps / "status.json").write_text(json.dumps(status), encoding="utf-8")
        got = self.run_write([self.src(sid)], {sid: S.outcome(sid, "no-file", "HTTP 403")})
        self.assertEqual(
            (old, S.entry("archive", "2025-08-27", S.RUN_DAY, "kept", "HTTP 403")),
            (self.out_bytes(sid), got[sid]),
        )

    def test_no_file_with_readable_old_snapshot_and_no_status_entry_uses_front_matter(self) -> None:
        sid = "gone-no-status"
        old = self.write_old(sid, "front body\n")
        got = self.run_write([self.src(sid)], {sid: S.outcome(sid, "no-file", "HTTP 403")})
        self.assertEqual(old, self.out_bytes(sid))
        self.assertEqual(S.entry("live", S.PRIOR_DAY, S.RUN_DAY, "kept", "HTTP 403"), got[sid])

    def test_kept_source_with_unreadable_front_matter_writes_status_without_raising(self) -> None:
        (self.snaps / "kept-old.md").write_text("no front matter\n", encoding="utf-8")
        (self.snaps / "kept-new.md").write_text("---\nid: [broken\n---\n\nbody\n", encoding="utf-8")
        status = {"kept-old": S.entry("archive", "2025-08-27", S.PRIOR_DAY, "saved", "")}
        (self.snaps / "status.json").write_text(json.dumps(status), encoding="utf-8")
        outs = {sid: S.outcome(sid, "kept", "HTTP 500") for sid in ("kept-old", "kept-new")}
        got = self.run_write([self.src("kept-old"), self.src("kept-new")], outs)
        self.assertEqual(
            {
                "kept-old": S.entry("archive", "2025-08-27", S.RUN_DAY, "kept", "HTTP 500"),
                "kept-new": S.entry(None, None, S.RUN_DAY, "kept", "HTTP 500"),
            },
            got,
        )


if __name__ == "__main__":
    unittest.main()
