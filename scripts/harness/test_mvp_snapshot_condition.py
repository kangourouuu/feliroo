import unittest
from pathlib import Path

MVP_DIR = Path(__file__).resolve().parents[2] / "plans" / "261213-1642-san-jose-grounded-chat-mvp"


def assert_dated_pattern(test: unittest.TestCase, line: str) -> None:
    for token in ("chore/snapshots-2026-12-30", "Asia/Ho_Chi_Minh", "year-month-day"):
        test.assertIn(token, line)
    test.assertNotIn("chore/snapshots-version-day", line)


def find_condition_line(relative_path, marker):
    text = (MVP_DIR / relative_path).read_text(encoding="utf-8")
    matches = [line for line in text.splitlines() if marker in line]
    if len(matches) != 1:
        raise AssertionError(
            f"expected one line with {marker!r} in {relative_path}, got {len(matches)}"
        )
    return matches[0]


class MvpSnapshotConditionTest(unittest.TestCase):
    def test_mvp_phase06_condition_names_snapshot_branch(self):
        line = find_condition_line(
            "phase-06-deploy-on-a-small-vps.md",
            "- **The order of a release:**",
        )
        assert_dated_pattern(self, line)
        self.assertIn("develop", line)

    def test_mvp_plan_condition_names_snapshot_branch(self):
        line = find_condition_line(
            "plan.md",
            "to change AGENTS.md section 7 so that snapshots reach develop",
        )
        assert_dated_pattern(self, line)
        self.assertIn("only with a release", line)

    def test_mvp_phase01_condition_names_snapshot_branch(self):
        line = find_condition_line(
            "phase-01-collect-official-pages-from-us-server.md",
            "- **Condition from Step 6:**",
        )
        assert_dated_pattern(self, line)
        self.assertIn("never on a schedule", line)


if __name__ == "__main__":
    unittest.main()
