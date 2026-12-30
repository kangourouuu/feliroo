import importlib.util
import json
import unittest
from pathlib import Path
from typing import Any

SNAPSHOTS = Path(__file__).resolve().parent
FIXTURE = SNAPSHOTS / "fixtures" / "markup-removal-cases.json"


def load_checks() -> Any:
    path = SNAPSHOTS / "snapshot-checks.py"
    spec = importlib.util.spec_from_file_location("snapshot_checks", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SnapshotChecksTests(unittest.TestCase):
    checks: Any
    cases: dict[str, Any]

    @classmethod
    def setUpClass(cls):
        cls.checks = load_checks()
        cls.cases = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_bold_markdown_matches_plain_phrase(self):
        self.assertTrue(self.checks.must_contain("within **10 days** of", "within 10 days"))

    def test_italic_and_combined_markup_match_plain_phrase(self):
        self.assertTrue(
            self.checks.must_contain("Report [**within** _10_ days](url)\\.", "within 10 days.")
        )

    def test_double_space_and_non_breaking_space_do_not_match_single_space(self):
        self.assertFalse(self.checks.must_contain("within  10 days of", "within 10 days"))
        self.assertFalse(self.checks.must_contain("within 10 days of", "within  10 days"))
        self.assertFalse(self.checks.must_contain("within\u00a010\u00a0days of", "within 10 days"))

    def test_markdown_link_matches_plain_phrase(self):
        self.assertTrue(self.checks.must_contain("within [10 days](url) of", "within 10 days of"))

    def test_escaped_underscore_matches(self):
        self.assertTrue(self.checks.must_contain("snake\\_case", "snake_case"))
        self.assertTrue(self.checks.must_contain("snake\\_case", "snakecase"))

    def test_typographic_single_quotes_do_not_match_straight_apostrophe(self):
        for q in "\u2018\u2019\u201a\u201b\u2032":
            self.assertFalse(self.checks.must_contain(f"alien{q}s address", "alien's address"))
        self.assertTrue(self.checks.must_contain("alien\u2019s address", "alien\u2019s address"))

    def test_typographic_double_quotes_do_not_match_straight_quote(self):
        for q in "\u201c\u201d\u201e\u2033":
            self.assertFalse(self.checks.must_contain(f"{q}Form AR-11{q}", '"Form AR-11"'))

    def test_en_dash_and_typographic_dashes_do_not_match_hyphen(self):
        for dash in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212":
            self.assertFalse(self.checks.must_contain(f"Form I{dash}751", "Form I-751"))

    def test_soft_hyphen_and_zero_width_space_do_not_match_plain_word(self):
        self.assertFalse(self.checks.must_contain("immi\u00adgration", "immigration"))
        self.assertFalse(self.checks.must_contain("immi\u200bgration", "immigration"))

    def test_case_difference_and_changed_number_or_empty_phrase_rejected(self):
        self.assertFalse(self.checks.must_contain("WITHIN 10 DAYS", "within 10 days"))
        self.assertFalse(self.checks.must_contain("Within 10 days", "within 10 days"))
        self.assertTrue(self.checks.must_contain("within 10 days", "within 10 days"))
        self.assertFalse(self.checks.must_contain("within **10 days**", "within 11 days"))
        for blank in ("", " ", "   ", "\t", "**", "** **"):
            self.assertFalse(self.checks.must_contain("within   10\t days", blank))
            self.assertEqual(
                "must_contain",
                self.checks.check_text("within   10\t days", None, blank),
            )

    def test_check_text_requires_exact_typographic_apostrophe(self):
        saved = "The alien\u2019s address within 10 days."
        self.assertEqual("must_contain", self.checks.check_text(saved, None, "alien's address"))
        self.assertIsNone(self.checks.check_text(saved, None, "alien\u2019s address"))
        self.assertIn("\u2019", saved)

    def test_markup_fixture_pairs_and_must_fail_cases(self):
        self.assertTrue(self.cases["pairs"] and self.cases["must_fail"])
        for pair in self.cases["pairs"]:
            self.assertEqual(pair["output"], self.checks.remove_markup(pair["input"]))
        for entry in self.cases["must_fail"]:
            self.assertFalse(self.checks.must_contain(entry["passage"], entry["quote"]))

    def test_check_text_rejects_empty_missing_phrase_and_shrink(self):
        old_text = "within 10 days of change" * 2
        for blank in ("", "   ", "\n\t\u00a0 "):
            self.assertEqual("empty text", self.checks.check_text(blank, old_text, "10 days"))
        self.assertEqual("must_contain", self.checks.check_text("Denied", old_text, "10 days"))
        half = old_text[: len(old_text) // 2]
        self.assertIsNone(self.checks.check_text(half, old_text, "within 10 days"))
        self.assertEqual("shrink", self.checks.check_text(half[:-1], old_text, "within 10 days"))


if __name__ == "__main__":
    unittest.main()
