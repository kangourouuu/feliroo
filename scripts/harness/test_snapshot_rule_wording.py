import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_repo_text(relative_path):
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


def agents_section_six():
    text = read_repo_text("AGENTS.md")
    return text.split("## 6.", 1)[1].split("## 7.", 1)[0]


def agents_step(prefix):
    return next(line for line in agents_section_six().splitlines() if line.startswith(prefix))


def line_starting_with(text, prefix):
    return next(line for line in text.splitlines() if line.startswith(prefix))


RULE_SCOPE_COMMAND = "python3 scripts/harness/rule-scope.py match --rules-dir .agents/rules"
RULES_READ_LINE = "`Rules read:`"
RULES_AFTER_REVIEWED_COMMIT = "directly after the `Reviewed commit` line"
PLAN_PATH_PHRASE = "the plan's own `plans/` path and every file the plan names"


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

    def test_blind_review_skill_lists_matching_rules_before_verdict(self):
        skill = read_repo_text(".agents/skills/blind-review/SKILL.md")
        self.assertIn(RULE_SCOPE_COMMAND, skill)
        self.assertIn(PLAN_PATH_PHRASE, skill)
        self.assertIn("directly after the `Reviewed commit` line", skill)
        self.assertIn(RULES_READ_LINE, skill)
        self.assertLess(skill.index(RULE_SCOPE_COMMAND), skill.index("Write the verdict"))

    def test_agents_md_pr_review_step_reads_matching_rules(self):
        step_seven = agents_step("7. **Blind PR review.**")
        self.assertIn(RULE_SCOPE_COMMAND, step_seven)
        self.assertIn(RULES_READ_LINE, step_seven)

    def test_agents_md_plan_review_step_reads_matching_rules(self):
        step_two = agents_step("2. **Blind plan review.**")
        self.assertIn(RULE_SCOPE_COMMAND, step_two)
        self.assertIn(PLAN_PATH_PHRASE, step_two)
        self.assertIn(RULES_READ_LINE, step_two)

    def test_overview_blind_review_step_names_rules_read_line(self):
        overview = read_repo_text("docs/outer-harness-overview.md")
        step_six = line_starting_with(overview, "6. **Blind review.**")
        self.assertIn(RULE_SCOPE_COMMAND, step_six)
        self.assertIn(RULES_READ_LINE, step_six)

    def test_orchestrate_pr_checks_rules_read_line_in_verdict(self):
        skill = read_repo_text(".agents/skills/orchestrate-pr/SKILL.md")
        verdict_intro = line_starting_with(skill, "Validate the reviewer report")
        self.assertIn(RULES_READ_LINE, verdict_intro)

    def test_orchestrate_pr_pass_line_checks_rules_read_after_reviewed_commit(self):
        skill = read_repo_text(".agents/skills/orchestrate-pr/SKILL.md")
        pass_line = line_starting_with(skill, "- **On `PASS`:**")
        self.assertIn(RULES_READ_LINE, pass_line)
        self.assertIn("`Reviewed commit`", pass_line)
        self.assertLess(pass_line.index("`Reviewed commit`"), pass_line.index(RULES_READ_LINE))

    def test_pr_review_docs_place_rules_read_after_reviewed_commit(self):
        overview = read_repo_text("docs/outer-harness-overview.md")
        orchestrate_skill = read_repo_text(".agents/skills/orchestrate-pr/SKILL.md")
        lines = {
            "AGENTS.md": agents_step("7. **Blind PR review.**"),
            "docs/outer-harness-overview.md": line_starting_with(overview, "6. **Blind review.**"),
            ".agents/skills/orchestrate-pr/SKILL.md": line_starting_with(
                orchestrate_skill, "Validate the reviewer report"
            ),
        }
        for path, line in lines.items():
            with self.subTest(path=path):
                self.assertIn(RULES_READ_LINE, line)
                self.assertIn(RULES_AFTER_REVIEWED_COMMIT, line)

    def test_plan_evidence_rules_name_file_and_symbol_for_current_behaviour(self):
        rules = read_repo_text(".agents/rules/plan-evidence-rules.md")
        self.assertIn("names the file and symbol", rules)

    def test_plan_evidence_rules_match_claims_to_git_log(self):
        rules = read_repo_text(".agents/rules/plan-evidence-rules.md")
        self.assertIn("matches git log", rules)

    def test_plan_evidence_rules_map_goals_to_named_file(self):
        rules = read_repo_text(".agents/rules/plan-evidence-rules.md")
        self.assertIn("maps to a named file", rules)


if __name__ == "__main__":
    unittest.main()
