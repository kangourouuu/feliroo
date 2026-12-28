import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_repo_text(relative_path):
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


class RuleRunDocsTest(unittest.TestCase):
    def test_workflow_skips_the_trigger_for_a_rule_pr(self):
        self.assertIn(
            "It skips this step for a rule PR, whose head branch starts with `chore/rules-from-pr-`",
            read_repo_text("AGENTS.md"),
        )

    def test_workflow_stops_on_an_unreadable_comments_file(self):
        self.assertIn(
            "On exit 1 it does nothing. On exit 2 it stops and tells the user.",
            read_repo_text("AGENTS.md"),
        )

    def test_workflow_puts_the_batch_in_the_spec_file_first(self):
        self.assertIn(
            "into a fenced block in the worker's spec file. Then it starts the worker in a new worktree based on `origin/develop`",
            read_repo_text("AGENTS.md"),
        )

    def test_workflow_finishes_a_run_that_has_no_pr(self):
        self.assertIn(
            "A run that changes no rule file has no PR, so the orchestrator finishes it without `--pr`",
            read_repo_text("AGENTS.md"),
        )

    def test_overview_names_the_trigger_step(self):
        self.assertIn(
            "`rule-scope.py trigger` then reads the PR's comments, unless the PR is a rule PR",
            read_repo_text("docs/outer-harness-overview.md"),
        )


if __name__ == "__main__":
    unittest.main()
