import json
import runpy
import tempfile
import unittest
from pathlib import Path
from typing import Any

RULES_PATH = Path(__file__).resolve().parents[1] / "check-source-rules.py"
RULES: Any = runpy.run_path(str(RULES_PATH))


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

    def test_skips_must_contain_when_status_is_no_file_or_skipped(self):
        for result, reason in (("no-file", "HTTP 403"), ("skipped", "refresh: manual")):
            with self.subTest(result=result):
                self.write_snapshot("federal-page.md", "Changed wording.")
                self.write_snapshot(
                    "status.json",
                    json.dumps({"federal-page": {"result": result, "reason": reason}}),
                )
                self.assertEqual([], self.check(official_source()))

    def test_missing_snapshot_file_still_fails_when_status_is_no_file_or_skipped(self):
        for result, reason in (("no-file", "HTTP 403"), ("skipped", "refresh: manual")):
            with self.subTest(result=result):
                self.write_snapshot(
                    "status.json",
                    json.dumps({"federal-page": {"result": result, "reason": reason}}),
                )
                self.assertEqual(
                    ["snapshots/federal-page.md: missing snapshot file"],
                    self.check(official_source()),
                )

    def test_non_skip_results_and_missing_or_bad_status_still_check_must_contain(self):
        self.write_snapshot("federal-page.md", "Changed wording.")
        expected = ["snapshots/federal-page.md: missing must_contain 'within 10 days'"]
        for payload in (
            None,
            "{not json",
            "[]",
            json.dumps({}),
            json.dumps({"federal-page": "invalid-row"}),
            json.dumps({"federal-page": {"result": "skipped"}}),
            json.dumps({"federal-page": {"result": "no-file"}}),
            json.dumps({"federal-page": {"result": "skipped", "reason": ""}}),
            json.dumps({"federal-page": {"result": "skipped", "reason": "   "}}),
            json.dumps({"federal-page": {"result": "skipped", "reason": None}}),
            json.dumps({"federal-page": {"result": "no-file", "reason": 123}}),
            json.dumps({"federal-page": {"result": "skipped", "reason": ["HTTP 403"]}}),
            json.dumps({"federal-page": {"result": [], "reason": "refresh: manual"}}),
            json.dumps({"federal-page": {"result": {}, "reason": "HTTP 403"}}),
            json.dumps({"federal-page": {"result": "kept", "reason": "HTTP 503"}}),
            json.dumps({"federal-page": {"result": "saved", "reason": ""}}),
            json.dumps({"federal-page": {"result": "unchanged", "reason": ""}}),
        ):
            with self.subTest(payload=payload):
                status_file = self.snapshots / "status.json"
                if payload is None:
                    status_file.unlink(missing_ok=True)
                else:
                    status_file.write_text(payload, encoding="utf-8")
                self.assertEqual(expected, self.check(official_source()))

    def test_symlink_status_json_falls_back_to_checking_must_contain(self):
        self.write_snapshot("federal-page.md", "Changed wording.")
        outside = self.snapshots.parent / f"{self.snapshots.name}-status.json"
        row = {"federal-page": {"result": "skipped", "reason": "refresh: manual"}}
        outside.write_text(json.dumps(row), encoding="utf-8")
        self.addCleanup(outside.unlink, missing_ok=True)
        (self.snapshots / "status.json").symlink_to(outside)
        self.assertEqual(
            ["snapshots/federal-page.md: missing must_contain 'within 10 days'"],
            self.check(official_source()),
        )

    def test_symlink_snapshot_still_rejected_even_when_status_is_skipped(self):
        target = self.snapshots / "other.md"
        target.write_text("Changed wording.", encoding="utf-8")
        link = self.snapshots / "federal-page.md"
        link.symlink_to(target)
        self.write_snapshot(
            "status.json",
            json.dumps({"federal-page": {"result": "skipped", "reason": "refresh: manual"}}),
        )
        self.assertEqual(
            ["snapshots/federal-page.md: not a regular file"],
            self.check(official_source()),
        )


if __name__ == "__main__":
    unittest.main()
