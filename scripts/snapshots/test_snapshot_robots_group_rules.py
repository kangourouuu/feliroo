import importlib.util
import unittest
from pathlib import Path
from typing import Any

SNAPSHOT_DIR = Path(__file__).resolve().parent
MAX_CRAWL_DELAY = 60.0
UNUSABLE_ABC = "unusable Crawl-delay value 'abc'"


def load_robots() -> Any:
    spec: Any = importlib.util.spec_from_file_location(
        "snapshot_robots_group_rules", SNAPSHOT_DIR / "snapshot-robots.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class SnapshotRobotsGroupRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.robots = load_robots()

    def assert_skipped(self, text: str, reason: str) -> None:
        parser, _, error = self.robots.parse_robots(text.splitlines(), "feliroo", MAX_CRAWL_DELAY)
        self.assertIsNone(parser)
        self.assertEqual(reason, error)

    def test_unusable_crawl_delay_before_a_valid_one_skips_host(self) -> None:
        self.assert_skipped("User-agent: *\nCrawl-delay: abc\nCrawl-delay: 10\n", UNUSABLE_ABC)

    def test_agent_in_two_groups_counts_both_groups(self) -> None:
        for text in (
            "User-agent: *\nCrawl-delay: 10\nDisallow: /a\nUser-agent: *\nCrawl-delay: abc\n",
            "User-agent: *\nCrawl-delay: abc\nDisallow: /a\nUser-agent: *\nCrawl-delay: 10\n",
        ):
            with self.subTest(text=text):
                self.assert_skipped(text, UNUSABLE_ABC)

    def test_shared_group_with_star_not_first_still_applies(self) -> None:
        self.assert_skipped("User-agent: otherbot\nUser-agent: *\nCrawl-delay: abc\n", UNUSABLE_ABC)

    def test_first_of_two_partial_name_matches_applies(self) -> None:
        self.assert_skipped(
            "User-agent: fel\nCrawl-delay: abc\n\nUser-agent: roo\nDisallow: /x\n", UNUSABLE_ABC
        )

    def test_line_outside_rule_keys_leaves_group_open(self) -> None:
        self.assert_skipped(
            "User-agent: *\nSitemap: https://c.gov/s.xml\nUser-agent: otherbot\nCrawl-delay: abc\n",
            UNUSABLE_ABC,
        )

    def test_indented_unusable_crawl_delay_skips_host(self) -> None:
        self.assert_skipped("User-agent: *\n  Crawl-delay: abc\n", UNUSABLE_ABC)


if __name__ == "__main__":
    unittest.main()
