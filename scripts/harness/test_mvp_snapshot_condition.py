import unittest
from pathlib import Path

MVP_DIR = Path(__file__).resolve().parents[2] / "plans" / "261213-1642-san-jose-grounded-chat-mvp"
SNAPSHOT_BRANCH = "chore/snapshots-version-day"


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
        self.assertIn(SNAPSHOT_BRANCH, line)
        self.assertIn("develop", line)

    def test_mvp_plan_condition_names_snapshot_branch(self):
        line = find_condition_line(
            "plan.md",
            "to change AGENTS.md section 7 so that snapshots reach develop",
        )
        self.assertIn(SNAPSHOT_BRANCH, line)
        self.assertIn("only with a release", line)

    def test_mvp_phase01_condition_names_snapshot_branch(self):
        line = find_condition_line(
            "phase-01-collect-official-pages-from-us-server.md",
            "- **Condition from Step 6:**",
        )
        self.assertIn(SNAPSHOT_BRANCH, line)
        self.assertIn("never on a schedule", line)


if __name__ == "__main__":
    unittest.main()
