import os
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
        self.assertFalse(self.archive_root.exists())
        for line in (
            f"orca worktree rm --worktree {shlex.quote(f'path:{self.author}')}",
            f"git push origin --delete {HEAD}",
            "git branch -D user/author",
        ):
            self.assertIn(line, output)

    def test_apply_removes_worktree_and_preserves_flat_and_nested_notes(self):
        put(self.author, ".agent-runs/notes.md", "note\n")
        put(self.author, ".agent-runs/pr-body.md", "body\n")
        put(self.reviewer, ".agent-runs/sub/deep/note.bin", "nested\n")
        put(self.author, ".ruff_cache/.gitignore", "*\n")
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertFalse(self.author.exists())
        self.assertEqual(self.branches(self.repo), {"main", "develop", "user/other"})
        for rel, body in (
            ("notes.md", "note\n"),
            ("pr-body.md", "body\n"),
            ("sub/deep/note.bin", "nested\n"),
        ):
            dest = self.archive_root / rel
            self.assertIn(f"preserved: {dest}", output)
            self.assertEqual(dest.read_text(encoding="utf-8"), body)

    def test_apply_rejects_symlinks_and_conflicts_and_keeps_worktree(self):
        target = self.root / "secret.txt"
        target.write_text("secret\n", encoding="utf-8")
        try:
            (self.author / ".agent-runs" / "link.md").symlink_to(target)
        except OSError as err:
            if getattr(err, "winerror", None) == 1314:
                self.skipTest("symlink privilege unavailable on Windows")
            raise
        code, output = self.run_cleanup("--apply")
        self.assertEqual((code, self.author.exists(), self.archive_root.exists()), (1, True, False))
        self.assertIn("symlink", output.lower())
        (self.author / ".agent-runs" / "link.md").unlink()
        put(self.author, ".agent-runs/shared.md", "one\n")
        put(self.reviewer, ".agent-runs/shared.md", "two\n")
        self.assertEqual((self.run_cleanup("--apply")[0], self.archive_root.exists()), (1, False))
        put(self.reviewer, ".agent-runs/shared.md", "one\n")
        self.archive_root.mkdir(parents=True)
        (self.archive_root / "shared.md").write_text("other\n", encoding="utf-8")
        self.assertEqual(self.run_cleanup("--apply")[0], 1)
        self.assertEqual((self.archive_root / "shared.md").read_text(encoding="utf-8"), "other\n")
        (self.archive_root / "shared.md").write_text("one\n", encoding="utf-8")
        self.assertEqual((self.run_cleanup("--apply")[0], self.author.exists()), (0, False))

    def test_preserve_helper_guards_and_default_root(self):
        preserve = runpy.run_path(str(Path(__file__).with_name("cleanup-preserve.py")))
        self.assertEqual(
            preserve["default_archive_root"](17),
            Path(os.path.join(os.sep, "tmp", "feliroo-pr17-cleanup-artifacts", "notes")),
        )
        put(self.author, "other.md", "bad\n")
        (self.root / "escape.md").write_text("bad\n", encoding="utf-8")
        for bad in ("other.md", ".agent-runs/../escape.md"):
            with self.assertRaises(self.mod.StopCleanup) as caught:
                preserve["preserve_notes"](
                    {str(self.author): [bad]}, 12, self.mod.StopCleanup, self.archive_root
                )
            self.assertIn("invalid note path", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
