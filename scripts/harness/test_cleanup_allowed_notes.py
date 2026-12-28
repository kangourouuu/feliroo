import runpy
import shlex
import unittest
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cleanup" / "cleanup-test-case.py"
fixture = runpy.run_path(str(FIXTURE_PATH))
CleanupTestCase: Any = fixture["CleanupTestCase"]
HEAD, put = fixture["HEAD"], fixture["put"]


class AllowedNotesTests(CleanupTestCase):
    def test_pr_body_note_is_listed_and_does_not_stop(self):
        put(self.author, ".agent-runs/pr-body.md")
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertIn(f"Notes that would be lost in {self.author}: .agent-runs/pr-body.md", output)

    def test_notes_are_listed_in_name_order(self):
        put(self.author, ".agent-runs/pr-body.md")
        put(self.author, ".agent-runs/notes.md")
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertIn(
            f"Notes that would be lost in {self.author}: "
            ".agent-runs/notes.md, .agent-runs/pr-body.md",
            output,
        )

    def test_ruff_cache_files_pass_without_being_listed(self):
        put(self.author, ".ruff_cache/.gitignore", "*\n")
        put(
            self.author, ".ruff_cache/CACHEDIR.TAG", "Signature: 8a477f597d28d172789f06886806bc55\n"
        )
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertNotIn("Notes that would be lost", output)
        self.assertNotIn(".ruff_cache", output)

    def test_dry_run_with_allowed_files_changes_nothing_and_prints_the_commands(self):
        put(self.author, ".agent-runs/notes.md")
        put(self.author, ".agent-runs/pr-body.md")
        put(self.author, ".ruff_cache/.gitignore", "*\n")
        put(self.repo, ".agent-runs/run-log.jsonl")
        before = self.state()
        code, output = self.run_cleanup()
        self.assertEqual((code, self.state()), (0, before), output)
        for line in (
            f"orca worktree rm --worktree {shlex.quote(f'path:{self.author}')}",
            f"git push origin --delete {HEAD}",
            "git branch -D user/author",
        ):
            self.assertIn(line, output)

    def test_apply_removes_the_worktree_with_allowed_files_present(self):
        put(self.author, ".agent-runs/notes.md")
        put(self.author, ".agent-runs/pr-body.md")
        put(self.author, ".ruff_cache/.gitignore", "*\n")
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertFalse(self.author.exists())
        self.assertEqual(self.branches(self.repo), {"main", "develop", "user/other"})


if __name__ == "__main__":
    unittest.main()
