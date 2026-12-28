import runpy
import unittest
from pathlib import Path
from typing import Any

from test_check_sources_and_questions import (
    wiring_catalog,
    wiring_evaluation,
    wiring_question,
    wiring_reference,
)
from test_check_sources_report import MainTestCase, page

RULES: Any = runpy.run_path(str(Path(__file__).resolve().parents[1] / "check-source-rules.py"))


class SnapshotQuoteCheckTests(MainTestCase):
    def write_snapshot(self, name: str, content: str) -> None:
        snapshots = self.data / "snapshots"
        snapshots.mkdir(exist_ok=True)
        (snapshots / name).write_text(content, encoding="utf-8")

    def test_snapshot_change_breaking_source_check_refuses_pull_request(self):
        self.write_snapshot("federal-page.md", "Report within 10 days.")
        catalog = wiring_catalog(page("federal-page", must_contain="within 10 business days"))
        code, output = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsInstance(code, str)
        self.assertIn("federal-page.md", str(code))
        self.assertEqual("", output)

    def test_matching_phrase_passes_after_markup_removal(self):
        self.write_snapshot(
            "federal-page.md",
            "Report [**within** _10_ days](https://example.gov/report)\\.",
        )
        self.write_snapshot("status.json", "{}")
        catalog = wiring_catalog(page("federal-page"), wiring_reference())
        code, _ = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsNone(code)

    def test_word_for_word_check_rejects_case_whitespace_quote_and_dash_folding(self):
        cases = (
            ("within 10 days", "Report Within 10 days."),
            ("within 10 days", "Report within  10 days."),
            ("alien's entry", "Date of alien\u2019s entry."),
            ("Form I-751", "File Form I\u2013751 today."),
        )
        for phrase, snapshot_text in cases:
            with self.subTest(phrase=phrase, snapshot_text=snapshot_text):
                self.write_snapshot("federal-page.md", snapshot_text)
                catalog = wiring_catalog(page("federal-page", must_contain=phrase))
                code, output = self.run_main(catalog, wiring_evaluation(wiring_question()))
                self.assertIsInstance(code, str)
                self.assertIn("federal-page.md", str(code))
                self.assertEqual("", output)

    def test_missing_snapshot_file_for_official_source_fails(self):
        self.write_snapshot("status.json", "{}")
        catalog = wiring_catalog(page("federal-page"), wiring_reference())
        code, output = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsInstance(code, str)
        self.assertIn("federal-page.md", str(code))
        self.assertNotIn("reference-page.md", str(code))
        self.assertEqual("", output)

    def test_missing_snapshots_directory_passes(self):
        catalog = wiring_catalog(page("federal-page"), wiring_reference())
        code, _ = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsNone(code)

    def test_unowned_file_rejected_alongside_valid_snapshot(self):
        self.write_snapshot("federal-page.md", "Report within 10 days.")
        self.write_snapshot("extra.md", "extra")
        catalog = wiring_catalog(page("federal-page"))
        code, output = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsInstance(code, str)
        self.assertIn("extra.md", str(code))
        self.assertEqual("", output)

    def front_matter_snapshot(self, source_id: str, url: str, body: str) -> str:
        return (
            "---\n"
            f"id: {source_id}\n"
            "origin: live\n"
            "captured_on: '2026-12-28'\n"
            f"url: {url}\n"
            f"fetched_url: {url}\n"
            "content_hash: 0123456789abcdef\n"
            "---\n\n"
            f"{body}"
        )

    def test_front_matter_is_ignored_when_checking_must_contain(self):
        url = "https://www.usa.gov/naturalization"
        source = page("usagov-naturalization", url=url, must_contain="naturalization")
        catalog = wiring_catalog(source)
        evaluation = wiring_evaluation(wiring_question(sources=["usagov-naturalization"]))
        for content in (
            self.front_matter_snapshot("usagov-naturalization", url, "404 Not Found"),
            f"---\nid: usagov-naturalization\nurl: {url}\n",
        ):
            with self.subTest(content=content):
                self.write_snapshot("usagov-naturalization.md", content)
                code, output = self.run_main(catalog, evaluation)
                self.assertIsInstance(code, str)
                self.assertIn(
                    "snapshots/usagov-naturalization.md: missing must_contain 'naturalization'",
                    str(code),
                )
                self.assertEqual("", output)
        passing = self.front_matter_snapshot(
            "usagov-naturalization", url, "Learn about naturalization."
        )
        self.write_snapshot("usagov-naturalization.md", passing)
        self.assertIsNone(self.run_main(catalog, evaluation)[0])

    def test_non_string_or_blank_must_contain_reports_source_error_without_crash(self):
        self.write_snapshot("federal-page.md", "Report within 10 days.")
        evaluation = wiring_evaluation(wiring_question())
        for bad_phrase in (None, 10, "   ", ["within 10 days"]):
            with self.subTest(must_contain=bad_phrase):
                catalog = wiring_catalog(page("federal-page", must_contain=bad_phrase))
                code, output = self.run_main(catalog, evaluation)
                self.assertEqual("federal-page: official source has no must_contain", code)
                self.assertEqual("", output)

    def test_symlink_snapshot_to_parent_sources_is_rejected(self):
        snapshots = self.data / "snapshots"
        snapshots.mkdir(exist_ok=True)
        (snapshots / "federal-page.md").symlink_to("../sources.yaml")
        catalog = wiring_catalog(page("federal-page"))
        code, output = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsInstance(code, str)
        self.assertIn("snapshots/federal-page.md: not a regular file", str(code))
        self.assertEqual("", output)
        self.assertEqual(
            ["snapshots/federal-page.md: not a regular file"],
            RULES["find_snapshot_text_errors"](snapshots, catalog["sources"]),
        )


if __name__ == "__main__":
    unittest.main()
