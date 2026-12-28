import unittest

from test_check_sources_and_questions import (
    wiring_catalog,
    wiring_evaluation,
    wiring_question,
    wiring_reference,
)
from test_check_sources_report import MainTestCase, page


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


if __name__ == "__main__":
    unittest.main()
