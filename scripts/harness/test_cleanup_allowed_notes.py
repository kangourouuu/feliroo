import os
import runpy
import shlex
import shutil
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

    def symlink(self, path: Path, target: Path) -> None:
        try:
            path.symlink_to(target)
        except OSError as err:
            if getattr(err, "winerror", None) == 1314:
                self.skipTest("symlink privilege unavailable on Windows")
            raise

    def test_apply_rejects_symlinks_and_conflicts_and_keeps_worktree(self):
        target = self.root / "secret.txt"
        target.write_text("secret\n", encoding="utf-8")
        self.symlink(self.author / ".agent-runs" / "link.md", target)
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

    def test_apply_rejects_ancestor_descendant_collisions_without_partial_write(self):
        put(self.author, ".agent-runs/keep.md", "k\n")
        put(self.author, ".agent-runs/sub/note.md", "n\n")
        put(self.reviewer, ".agent-runs/sub", "f\n")
        self.assert_stops("archive conflict")
        shutil.rmtree(self.author / ".agent-runs" / "sub")
        (self.reviewer / ".agent-runs" / "sub").unlink()
        put(self.author, ".agent-runs/sub", "f\n")
        put(self.reviewer, ".agent-runs/sub/note.md", "n\n")
        self.assert_stops("archive conflict")

    def test_preserve_helper_guards_and_default_root(self):
        preserve = runpy.run_path(str(Path(__file__).with_name("cleanup-preserve.py")))
        fn, stop = preserve["preserve_notes"], self.mod.StopCleanup
        want = Path(os.path.join(os.sep, "tmp", "feliroo-pr17-cleanup-artifacts", "notes"))
        self.assertEqual(preserve["default_archive_root"](17), want)
        put(self.author, ".agent-runs/notes.md", "note\n")
        put(self.author, ".agent-runs/sub/note.md", "sub\n")
        put(self.author, "other.md", "bad\n")
        (self.root / "escape.md").write_text("bad\n", encoding="utf-8")
        bad = (
            "other.md .agent-runs/../escape.md .agent-runs/./notes.md "
            ".agent-runs/. .agent-runs/sub//note.md .agent-runs/"
        )
        for rel in bad.split():
            with self.assertRaises(stop, msg=rel) as caught:
                fn({str(self.author): [rel]}, 12, stop, self.archive_root)
            self.assertIn("invalid note path", str(caught.exception))

        def deny(wt: Path, note: str, root: Path = self.archive_root) -> None:
            with self.assertRaises(stop):
                fn({str(wt): [note]}, 12, stop, root)

        deny(self.author, ".agent-runs/missing.md")
        real_runs = self.root / "real_runs"
        put(real_runs, "notes.md", "note\n")
        shutil.rmtree(self.reviewer / ".agent-runs")
        self.symlink(self.reviewer / ".agent-runs", real_runs)
        deny(self.reviewer, ".agent-runs/notes.md")
        real_arch, link_arch = self.root / "real_arch", self.root / "link_arch"
        real_arch.mkdir()
        self.symlink(link_arch, real_arch)
        deny(self.author, ".agent-runs/notes.md", link_arch)
        self.archive_root.mkdir()
        (self.archive_root / "sub").write_text("not-dir\n", encoding="utf-8")
        deny(self.author, ".agent-runs/sub/note.md")
        (self.archive_root / "sub").unlink()
        self.symlink(self.archive_root / "sub", real_arch)
        deny(self.author, ".agent-runs/sub/note.md")
        (self.archive_root / "dir_dest").mkdir()
        put(self.author, ".agent-runs/dir_dest", "f\n")
        deny(self.author, ".agent-runs/dir_dest")
        target = self.root / "same.md"
        target.write_text("note\n", encoding="utf-8")
        self.symlink(self.archive_root / "notes.md", target)
        deny(self.author, ".agent-runs/notes.md")


if __name__ == "__main__":
    unittest.main()
