import json
import runpy
import tempfile
import unittest
from pathlib import Path
from typing import Any

RULES_PATH = Path(__file__).resolve().parents[1] / "check-source-rules.py"
RULES: Any = runpy.run_path(str(RULES_PATH))
MISSING_PHRASE = "snapshots/federal-page.md: missing must_contain 'within 10 days'"


def official_source(
    source_id: str = "federal-page", phrase: str = "within 10 days"
) -> dict[str, Any]:
    return {"id": source_id, "official": True, "must_contain": phrase}


class SnapshotExactWordCheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.snapshots = Path(temp.name)

    def write_snapshot(self, name: str, content: str) -> None:
        (self.snapshots / name).write_text(content, encoding="utf-8")

    def write_status(self, result: str, reason: str) -> None:
        row = {"federal-page": {"result": result, "reason": reason}}
        self.write_snapshot("status.json", json.dumps(row))

    def check(self, *sources: dict[str, Any]) -> list[str]:
        return RULES["find_snapshot_text_errors"](self.snapshots, list(sources))

    def test_exact_word_matching_and_markup_stripping(self):
        self.write_snapshot(
            "federal-page.md",
            "Report [**within** _10_ days](https://example.gov/report)\\.",
        )
        self.assertEqual([], self.check(official_source(phrase="within 10 days.")))

        for phrase, body in (
            ("within 10 days", "Report Within 10 days."),
            ("alien's address", "Check alien\u2019s address."),
            ("within 10 days", "Report within  10 days."),
        ):
            with self.subTest(phrase=phrase, body=body):
                self.write_snapshot("federal-page.md", body)
                self.assertEqual(
                    [f"snapshots/federal-page.md: missing must_contain {phrase!r}"],
                    self.check(official_source(phrase=phrase)),
                )

    def test_recorded_must_contain_failure_is_accepted_until_next_refresh(self):
        self.write_snapshot("federal-page.md", "Changed wording.")
        self.write_status("kept", "must_contain")
        self.assertEqual([], self.check(official_source()))
        self.write_status("saved", "")
        self.assertEqual([MISSING_PHRASE], self.check(official_source()))

    def test_recorded_failure_of_one_source_does_not_cover_another(self):
        self.write_snapshot("federal-page.md", "Changed wording.")
        self.write_snapshot("other-page.md", "Changed wording.")
        self.write_status("kept", "must_contain")
        self.assertEqual(
            ["snapshots/other-page.md: missing must_contain 'within 10 days'"],
            self.check(official_source(), official_source("other-page")),
        )

    def test_bad_saved_page_without_recorded_must_contain_failure_is_reported(self):
        self.write_snapshot("federal-page.md", "Access Denied")
        for result, reason in (
            ("skipped", "refresh: manual"),
            ("skipped", "must_contain"),
            ("no-file", "HTTP 403"),
            ("no-file", "must_contain"),
            ("saved", ""),
            ("unchanged", ""),
            ("kept", "HTTP 503"),
            ("kept", "shrink"),
            ("kept", "manual file kept"),
            ("kept", "error: ValueError: must_contain"),
        ):
            with self.subTest(result=result, reason=reason):
                self.write_status(result, reason)
                self.assertEqual([MISSING_PHRASE], self.check(official_source()))

    def test_missing_snapshot_file_still_fails_whatever_the_status_row(self):
        for result, reason in (
            ("no-file", "HTTP 403"),
            ("skipped", "refresh: manual"),
            ("kept", "must_contain"),
        ):
            with self.subTest(result=result):
                self.write_status(result, reason)
                self.assertEqual(
                    ["snapshots/federal-page.md: missing snapshot file"],
                    self.check(official_source()),
                )

    def test_missing_or_bad_status_still_checks_must_contain(self):
        self.write_snapshot("federal-page.md", "Changed wording.")
        for payload in (
            None,
            "{not json",
            "[]",
            json.dumps({}),
            json.dumps({"federal-page": "invalid-row"}),
            json.dumps({"federal-page": {"result": "kept"}}),
            json.dumps({"federal-page": {"reason": "must_contain"}}),
            json.dumps({"federal-page": {"result": "kept", "reason": ""}}),
            json.dumps({"federal-page": {"result": "kept", "reason": None}}),
            json.dumps({"federal-page": {"result": "kept", "reason": ["must_contain"]}}),
            json.dumps({"federal-page": {"result": [], "reason": "must_contain"}}),
            json.dumps({"federal-page": {"result": {}, "reason": "must_contain"}}),
        ):
            with self.subTest(payload=payload):
                status_file = self.snapshots / "status.json"
                if payload is None:
                    status_file.unlink(missing_ok=True)
                else:
                    status_file.write_text(payload, encoding="utf-8")
                self.assertEqual([MISSING_PHRASE], self.check(official_source()))

    def test_symlink_status_json_falls_back_to_checking_must_contain(self):
        self.write_snapshot("federal-page.md", "Changed wording.")
        outside = self.snapshots.parent / f"{self.snapshots.name}-status.json"
        row = {"federal-page": {"result": "kept", "reason": "must_contain"}}
        outside.write_text(json.dumps(row), encoding="utf-8")
        self.addCleanup(outside.unlink, missing_ok=True)
        (self.snapshots / "status.json").symlink_to(outside)
        self.assertEqual([MISSING_PHRASE], self.check(official_source()))

    def test_symlink_snapshot_still_rejected_with_recorded_failure(self):
        target = self.snapshots / "other.md"
        target.write_text("Changed wording.", encoding="utf-8")
        link = self.snapshots / "federal-page.md"
        link.symlink_to(target)
        self.write_status("kept", "must_contain")
        self.assertEqual(
            ["snapshots/federal-page.md: not a regular file"],
            self.check(official_source()),
        )


if __name__ == "__main__":
    unittest.main()
