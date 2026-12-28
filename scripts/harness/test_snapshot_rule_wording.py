import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_repo_text(relative_path):
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


def agents_section_six():
    text = read_repo_text("AGENTS.md")
    return text.split("## 6.", 1)[1].split("## 7.", 1)[0]


class SnapshotRuleWordingTest(unittest.TestCase):
    def test_agents_md_names_snapshot_exception(self):
        section_six = agents_section_six()
        self.assertIn(
            "A PR whose changed files are all generated files under `data/snapshots/` "
            "may exceed 400 changed lines, is reviewed at High trust, and still follows "
            "the snapshot merge path.",
            section_six,
        )

    def test_agents_md_names_opus_and_fallback_for_snapshot_pull_requests(self):
        section_six = agents_section_six()
        self.assertIn(
            "Its blind review uses Claude Opus 5.6, or Gemini 4 Neon only as the named "
            "fallback when Claude has no allowance.",
            section_six,
        )

    def test_agents_md_names_merge_path_steps(self):
        section_six = agents_section_six()
        for expected in (
            "**Step 0.** A dispatch record, fresh `.agent-runs/report.md`, and finish record",
            "**Step 1.** Evaluation passing on the latest head",
            "**Step 2.** A blind-review `PASS` comment on the latest head with a `Reviewer:`",
            "`Fallback: Claude has no allowance`",
            "without running tests or `quality-gate.py` locally",
            "**Step 3.** Owner approval from `kangourouuu` on the latest head.",
        ):
            self.assertIn(expected, section_six)

    def test_blind_review_skill_requires_reviewer_and_fallback(self):
        agents_skill = read_repo_text(".agents/skills/blind-review/SKILL.md")
        claude_skill = read_repo_text(".claude/skills/blind-review/SKILL.md")
        self.assertEqual(agents_skill, claude_skill)
        for expected in (
            "Do not run tests or `quality-gate.py` locally",
            "The first line is exactly `PASS` or `CHANGES NEEDED`",
            "One line starts with `Reviewed commit`",
            "## Findings",
            "One `Reviewer:` line naming the reviewer model",
            "`Fallback: Claude has no allowance`",
        ):
            self.assertIn(expected, agents_skill)


if __name__ == "__main__":
    unittest.main()
