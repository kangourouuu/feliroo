import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_agents_md():
    return (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")


class AgentsSnapshotBranchTest(unittest.TestCase):
    def test_agents_md_names_snapshot_branch(self):
        text = read_agents_md()
        self.assertIn("## 7. Branches and commits", text)
        section = text.split("## 7. Branches and commits", 1)[1].split("## 8.", 1)[0]
        self.assertIn("Nobody pushes to either directly.", section)
        refresh_lines = [
            line for line in section.splitlines() if "scheduled snapshot refresh" in line
        ]
        self.assertEqual(len(refresh_lines), 1)
        line = refresh_lines[0]
        self.assertIn("`data/snapshots/`", line)
        self.assertIn("`chore/snapshots-`", line)
        self.assertIn("Asia/Ho_Chi_Minh", line)
        self.assertIn("year-month-day", line)
        self.assertIn("`chore/snapshots-2026-12-30`", line)
        self.assertNotIn("chore/snapshots-version-day", line)
        self.assertIn("no other file", line)
        self.assertIn("deleted after merge", line)
        self.assertRegex(line, r"reach(?:es)? `develop` only by pull request")
        self.assertNotIn("directly to `develop`", text)


if __name__ == "__main__":
    unittest.main()
