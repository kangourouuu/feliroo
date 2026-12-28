import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

S = SimpleNamespace(
    **runpy.run_path(str(Path(__file__).resolve().with_name("snapshot-hash-test-support.py")))
)
HashGateCase: Any = S.HashGateCase


class SavedSnapshotTests(HashGateCase):
    def test_saved_snapshot_records_sha256_of_its_stored_text(self) -> None:
        sid, text = "new-one", "fresh body\n"
        got = self.run_write([self.src(sid)], {sid: S.saved(sid, text)})
        meta, body = self.read_out(sid)
        want = (S.text_hash(text), text, S.entry("live", S.RUN_DAY, S.RUN_DAY, "saved", ""))
        self.assertEqual(want, (meta["content_hash"], body, got[sid]))

    def test_same_text_on_live_snapshot_keeps_old_bytes_and_marks_unchanged(self) -> None:
        for sid, text in (("same-live", "same\n"), ("crlf-live", "line one\r\nline two\r\n")):
            old = self.write_old(sid, text)
            got = self.run_write([self.src(sid)], {sid: S.saved(sid, text)})
            meta, body = self.read_out(sid)
            self.assertEqual(old, self.out_bytes(sid), sid)
            unchanged = S.entry("live", S.PRIOR_DAY, S.RUN_DAY, "unchanged", "")
            self.assertEqual(unchanged, got[sid], sid)
            self.assertEqual((text, meta["content_hash"]), (body, S.text_hash(body)), sid)

    def test_same_text_with_matching_ecfr_date_and_fetched_url_is_unchanged(self) -> None:
        sid, body = "same-ecfr", "rule\n"
        old = self.write_old(sid, body, url=S.ECFR_URL, fetched=S.ECFR_API, ecfr="2026-12-17")
        outcome = S.saved(sid, body, fetched=S.ECFR_API, ecfr="2026-12-17")
        got = self.run_write([self.src(sid, S.ECFR_URL)], {sid: outcome})
        self.assertEqual(old, self.out_bytes(sid))
        self.assertEqual(S.entry("live", S.PRIOR_DAY, S.RUN_DAY, "unchanged", ""), got[sid])

    def test_same_text_on_archive_snapshot_is_saved_as_live_with_new_capture_date(self) -> None:
        sid = "archive-same"
        old = self.write_old(sid, "same\n", origin="archive", day="2025-08-27")
        got = self.run_write([self.src(sid)], {sid: S.saved(sid, "same\n")})
        meta, _ = self.read_out(sid)
        self.assertEqual(
            (("live", S.RUN_DAY), S.entry("live", S.RUN_DAY, S.RUN_DAY, "saved", "")),
            ((meta["origin"], str(meta["captured_on"])), got[sid]),
        )
        self.assertNotEqual(old, self.out_bytes(sid))

    def test_changed_text_is_saved_with_new_hash_capture_date_and_bytes(self) -> None:
        sid, new = "changed", "new text\n"
        old = self.write_old(sid, "old text\n")
        got = self.run_write([self.src(sid)], {sid: S.saved(sid, new)})
        meta, body = self.read_out(sid)
        self.assertEqual(
            (S.text_hash(new), new, S.RUN_DAY, S.entry("live", S.RUN_DAY, S.RUN_DAY, "saved", "")),
            (meta["content_hash"], body, str(meta["captured_on"]), got[sid]),
        )
        self.assertNotEqual(old, self.out_bytes(sid))

    def test_changed_url_fetched_url_or_ecfr_date_saves_fresh_snapshot(self) -> None:
        cases: tuple[tuple[dict[str, str], dict[str, str]], ...] = (
            ({"url": "https://example.gov/moved"}, {}),
            ({"fetched": "https://example.gov/old-final"}, {}),
            ({"ecfr": "2026-12-10"}, {"ecfr": "2026-12-17"}),
            ({}, {"ecfr": "2026-12-17"}),
            ({"ecfr": "2026-12-17"}, {}),
        )
        for index, (old_kw, new_kw) in enumerate(cases):
            sid = f"moved-{index}"
            self.write_old(sid, "same\n", **old_kw)
            got = self.run_write([self.src(sid)], {sid: S.saved(sid, "same\n", **new_kw)})
            meta, _ = self.read_out(sid)
            self.assertEqual(
                (S.entry("live", S.RUN_DAY, S.RUN_DAY, "saved", ""), S.RUN_DAY),
                (got[sid], str(meta["captured_on"])),
                sid,
            )

    def test_damaged_body_with_unchanged_hash_line_is_saved_not_unchanged(self) -> None:
        self.write_old("damaged", "original\n")
        sid, path = "damaged", self.snaps / "damaged.md"
        path.write_text(path.read_text(encoding="utf-8").replace("original", "damaged"))
        self.assertIn(S.text_hash("original\n"), path.read_text(encoding="utf-8"))
        got = self.run_write([self.src(sid)], {sid: S.saved(sid, "original\n")})
        self.assertEqual(
            (S.entry("live", S.RUN_DAY, S.RUN_DAY, "saved", ""), "original\n"),
            (got[sid], self.read_out(sid)[1]),
        )

    def test_unreadable_old_snapshot_is_replaced_without_stopping_the_run(self) -> None:
        raws = ("no front matter here\n", "---\nid: [unclosed\n---\n\nbody\n")
        for index, raw in enumerate(raws):
            sid = f"unreadable-{index}"
            (self.snaps / f"{sid}.md").write_text(raw, encoding="utf-8")
            got = self.run_write([self.src(sid)], {sid: S.saved(sid, "fresh\n")})
            self.assertEqual(
                (S.entry("live", S.RUN_DAY, S.RUN_DAY, "saved", ""), "fresh\n"),
                (got[sid], self.read_out(sid)[1]),
                sid,
            )


if __name__ == "__main__":
    unittest.main()
