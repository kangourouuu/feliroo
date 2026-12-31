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
            "**Step 2.** A blind-review `PASS` comment on the latest head",
            "**Step 3.** Owner approval from `kangourouuu` on the latest head.",
        ):
            self.assertIn(expected, section_six)
        step_two_lines = [
            line for line in section_six.splitlines() if line.startswith("- **Step 2.**")
        ]
        self.assertEqual(len(step_two_lines), 1)
        step_two = step_two_lines[0]
        for expected in (
            "`PASS` on line 1",
            "`Reviewer: claude-opus-5-6` or `Reviewer: gemini-4-neon` on line 2",
            "`Fallback: Claude has no allowance` on line 3 only for `gemini-4-neon`",
            "full head commit on a `Reviewed commit` line after those lines",
            "without running tests or `quality-gate.py` locally",
        ):
            self.assertIn(expected, step_two)
        self.assertNotIn("Claude Opus 5.6", step_two)
        self.assertNotIn("Gemini 4 Neon", step_two)

    def test_blind_review_skill_requires_reviewer_and_fallback(self):
        agents_skill = read_repo_text(".agents/skills/blind-review/SKILL.md")
        claude_skill = read_repo_text(".claude/skills/blind-review/SKILL.md")
        self.assertEqual(agents_skill, claude_skill)
        expected_lines = [
            "Line 1 is exactly `PASS` or `CHANGES NEEDED`",
            "Line 2 is `Reviewer: claude-opus-5-6` (or `Reviewer: gemini-4-neon` for the fallback)",
            "For `gemini-4-neon`, line 3 is exactly `Fallback: Claude has no allowance`",
            "After those lines, one line starts with `Reviewed commit`",
        ]
        for expected in (
            "Do not run tests or `quality-gate.py` locally",
            "## Findings",
            *expected_lines,
        ):
            self.assertIn(expected, agents_skill)
        self.assertNotIn("Claude Opus 5.6", agents_skill)
        self.assertNotIn("Gemini 4 Neon", agents_skill)
        positions = [agents_skill.index(item) for item in expected_lines]
        self.assertEqual(positions, sorted(positions))


if __name__ == "__main__":
    unittest.main()
