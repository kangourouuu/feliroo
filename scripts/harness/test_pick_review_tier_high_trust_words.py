import runpy
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS_DIR / "pick-review-tier-test-support.py"))
GUARDED_HARNESS = runpy.run_path(str(HARNESS_DIR / "protected-paths.py"))["GUARDED_HARNESS"]
run_picker = SUPPORT["run_picker"]


def tier_for(picker, path):
    _, payload, _ = run_picker(
        picker,
        [
            "--stage",
            "pr",
            "--author",
            "claude",
            "--lines",
            "1",
            "--files",
            path,
            "--business-rule",
            "no",
        ],
    )
    return payload["tier"]


class TestPickReviewTierHighTrustWords(unittest.TestCase):
    picker = SUPPORT["load_picker_module"]()

    def assert_tier(self, path, expected):
        with self.subTest(path=path):
            self.assertEqual(tier_for(self.picker, path), expected)

    def test_every_guarded_harness_file_is_high_trust(self):
        self.assertTrue(GUARDED_HARNESS)
        for name in GUARDED_HARNESS:
            self.assert_tier(f"scripts/harness/{name}", "High trust")

    def test_unguarded_harness_files_stay_normal(self):
        for name in ["measure-prs.py", "pick-review-tier-test-support.py"]:
            self.assert_tier(f"scripts/harness/{name}", "Normal")

    def test_keywords_inside_longer_words_do_not_match(self):
        self.assert_tier("docs/capacity.md", "Small")
        self.assert_tier("docs/authority.md", "Small")
        self.assert_tier("scripts/author-notes.py", "Normal")

    def test_plural_city_and_county_words_match(self):
        for path in ["docs/cities.md", "docs/counties.md", "docs/quotes.md", "docs/numbers.md"]:
            self.assert_tier(path, "High trust")

    def test_auth_word_oauth_and_auth_prefixes_match(self):
        for path in [
            "lib/oauth.py",
            "scripts/authentication.py",
            "scripts/authorize.py",
            "scripts/authorisation.py",
        ]:
            self.assert_tier(path, "High trust")

    def test_singular_quote_number_and_whole_auth_word_match(self):
        for path in ["scripts/auth.py", "scripts/quote.py", "scripts/number.py"]:
            self.assert_tier(path, "High trust")

    def test_words_ending_in_security_match(self):
        for path in ["docs/cybersecurity.md", "docs/infosecurity.md"]:
            self.assert_tier(path, "High trust")

    def test_jurisdiction_passage_and_verify_match_python_names(self):
        for path in [
            "scripts/jurisdiction_map.py",
            "scripts/passage_search.py",
            "scripts/verify_answer.py",
        ]:
            self.assert_tier(path, "High trust")


if __name__ == "__main__":
    unittest.main()
