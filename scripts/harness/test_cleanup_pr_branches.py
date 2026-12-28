import runpy
import shlex
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cleanup" / "cleanup-test-case.py"
fixture = runpy.run_path(str(FIXTURE_PATH))
CleanupTestCase: Any = fixture["CleanupTestCase"]
HEAD, commit, git, put = (fixture[name] for name in ("HEAD", "commit", "git", "put"))


class CleanupTests(CleanupTestCase):
    def test_apply_removes_only_listed_worktrees_and_branches(self):
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.branches(self.repo), {"main", "develop", "user/other"})
        self.assertEqual(self.branches(self.origin), {"main", "develop"})
        self.assertEqual(
            [p.exists() for p in (self.author, self.reviewer, self.other)], [False, False, True]
        )

    def test_dry_run_changes_nothing_and_prints_the_commands(self):
        put(self.repo, ".agent-runs/run-log.jsonl")
        before = self.state()
        code, output = self.run_cleanup()
        self.assertEqual((code, self.state()), (0, before), output)
        self.assertEqual(
            [call[:3] for call in self.calls], [["gh", "pr", "view"], ["orca", "worktree", "list"]]
        )
        for line in (
            f"orca worktree rm --worktree {shlex.quote(f'path:{self.author}')}",
            f"git push origin --delete {HEAD}",
            "git branch -D user/author",
        ):
            self.assertIn(line, output)

    def test_only_allowed_ignored_files_pass(self):
        self.assertEqual(self.run_cleanup()[0], 0)
        for name in (
            "a/__pycache__/b.pyc",
            ".DS_Store",
            "web/node_modules/p/index.js",
            ".next/x",
            ".coverage",
        ):
            put(self.author, name)
        self.assertEqual(self.run_cleanup()[0], 0)
        for name in (".env.local", ".agent-runs/run-log.jsonl", "sub/.agent-runs/report.md"):
            with self.subTest(name=name):
                put(self.author, name)
                self.assert_stops(name)
                (self.author / name).unlink()
        put(self.author, ".agent-runs/notes.md")
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertIn(f"Notes that would be lost in {self.author}: .agent-runs/notes.md", output)

    def test_uncommitted_files_stop_the_run(self):
        for name in ("new.txt", "notes.sql"):
            with self.subTest(name=name):
                put(self.reviewer, name, "changed\n")
                self.assert_stops(f"uncommitted file in {self.reviewer}")
                git(self.reviewer, "add", name)
                self.assert_stops(f"uncommitted file in {self.reviewer}")
                git(self.reviewer, "reset", "--hard")

    def test_worktree_switched_after_logging_is_checked_and_its_branch_listed(self):
        git(self.reviewer, "switch", "-c", "user/later")
        self.assertIn("git branch -D user/later", self.run_cleanup()[1])
        commit(self.reviewer, "later.txt")
        self.assert_stops("user/later")

    def test_commits_outside_reviewed_head_and_develop_stop_the_run(self):
        git(self.author, "switch", "user/author")
        commit(self.author, "extra.txt")
        git(self.author, "switch", HEAD)
        self.assert_stops("user/author")
        git(self.repo, "branch", "-f", "user/author", "develop")
        git(self.reviewer, "switch", "--detach")
        commit(self.reviewer, "detached.txt")
        self.assert_stops(str(self.reviewer))

    def test_branch_tip_only_on_develop_is_accepted(self):
        fixer = self.add_worktree("fixer", "user/fixer")
        self.log.append(self.entry("fixer", "user/fixer"))
        self.assertNotEqual(git(self.repo, "rev-list", f"{self.reviewed}..user/fixer"), "")
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertIn("git branch -D user/fixer", output)
        commit(fixer, "unsaved.txt")
        self.assert_stops("user/fixer")

    def test_fetch_runs_before_any_other_command(self):
        for flags in ((), ("--apply",)):
            with (
                self.subTest(flags=flags),
                mock.patch.object(self.mod, "run_command", wraps=self.mod.run_command) as runner,
            ):
                code, output = self.run_cleanup(*flags)
                self.assertEqual(code, 0, output)
                self.assertEqual(runner.call_args_list[0].args[0], ["git", "fetch", "origin"])

    def test_remote_head_with_a_newer_commit_stops_the_run(self):
        newer = commit(self.other, "newer.txt")
        git(self.other, "push", "--force", "origin", f"{newer}:refs/heads/{HEAD}")
        self.assert_stops(f"origin/{HEAD}")

    def test_worktree_whose_pr_number_is_logged_only_at_finish_is_found(self):
        finish = self.entry("reviewer", "user/reviewer", event="finish")
        self.log = [self.log[0], self.entry("reviewer", "user/reviewer", pr=None), finish]
        self.assertIn(f"path:{self.reviewer}", self.run_cleanup()[1])
        self.log.pop()
        self.assertNotIn(f"path:{self.reviewer}", self.run_cleanup()[1])

    def test_merge_that_differs_from_the_pull_request_stops_the_run(self):
        original = self.pull["mergeCommit"]["oid"]
        for text in ("-- new note\nselect 1;\n", "-- new note\r\n-- kept note\nselect 1;\n"):
            with self.subTest(text=text):
                git(self.repo, "reset", "--hard", original)
                (self.repo / "notes.sql").write_bytes(text.encode())
                git(self.repo, "commit", "-a", "--amend", "--no-edit")
                git(self.repo, "push", "--force", "origin", "develop")
                self.pull["mergeCommit"] = {"oid": git(self.repo, "rev-parse", "HEAD")}
                self.assert_stops("does not match")

    def test_protected_branches_are_never_listed(self):
        self.log = [self.entry("author", "develop"), self.entry("reviewer", "main")]
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.branches(self.repo), {"main", "develop", "user/author", "user/other"})

    def test_main_checkout_and_current_worktree_are_never_removed(self):
        self.assert_stops("running inside", cwd=self.author)
        self.log.append(self.entry("repo", "develop"))
        self.assert_stops("main checkout")

    def test_unlogged_worktree_on_a_listed_branch_is_checked_and_removed(self):
        self.log = [self.log[1] | {"created_on_branch": "user/author"}]
        self.assertIn(f"path:{self.author}", self.run_cleanup()[1])
        put(self.author, "new.txt")
        self.assert_stops("new.txt")

    def test_worktree_and_remote_branch_already_removed_are_skipped(self):
        git(self.repo, "worktree", "remove", str(self.reviewer))
        git(self.repo, "push", "origin", "--delete", HEAD)
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertNotIn("git push", output)
        self.assertEqual(self.branches(self.repo), {"main", "develop", "user/other"})

    def test_failed_removal_stops_and_prints_what_is_left(self):
        self.fail_removal = True
        before = self.state()[:3]
        code, output = self.run_cleanup("--apply")
        self.assertEqual((code, self.state()[:3]), (1, before), output)
        self.assertIn("git branch -D user/author", output.split("Not done:")[1])


if __name__ == "__main__":
    unittest.main()
