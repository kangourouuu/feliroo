import runpy
import shlex
import unittest
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cleanup" / "cleanup-test-case.py"
fixture = runpy.run_path(str(FIXTURE_PATH))
CleanupTestCase: Any = fixture["CleanupTestCase"]
HEAD, PR, commit, git, put = (fixture[name] for name in ("HEAD", "PR", "commit", "git", "put"))
OUTSIDE = "has commits outside the reviewed head and origin/develop"


class SameTreeTipTests(CleanupTestCase):
    def setUp(self):
        super().setUp()
        tree = git(self.repo, "rev-parse", f"{self.reviewed}^{{tree}}")
        self.rebased = git(
            self.repo, "commit-tree", tree, "-p", "main", "-m", "[chore] Rebased change"
        )
        self.assertNotEqual(self.rebased, self.reviewed)

    def push_head(self, tip: str) -> None:
        git(self.repo, "push", "--force", "origin", f"{tip}:refs/heads/{HEAD}")

    def assert_cleans_up(self, command: str) -> None:
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertIn(command, output)

    def test_remote_tip_with_the_reviewed_tree_is_accepted(self):
        self.push_head(self.rebased)
        self.assert_cleans_up(f"git push origin --delete {HEAD}")

    def test_local_branch_tip_with_the_reviewed_tree_is_accepted(self):
        git(self.repo, "branch", "-f", "user/author", self.rebased)
        self.assert_cleans_up("git branch -D user/author")

    def test_worktree_head_with_the_reviewed_tree_is_accepted(self):
        git(self.reviewer, "switch", "--detach", self.rebased)
        self.assert_cleans_up(f"path:{self.reviewer}")

    def test_apply_removes_branches_whose_tips_have_the_reviewed_tree(self):
        self.push_head(self.rebased)
        git(self.reviewer, "reset", "--hard", self.rebased)
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.branches(self.repo), {"main", "develop", "user/other"})
        self.assertEqual(self.branches(self.origin), {"main", "develop"})

    def test_rewritten_tip_with_a_different_tree_stops_the_run(self):
        git(self.other, "reset", "--hard", self.rebased)
        (self.other / "notes.sql").write_text("select 2;\n", encoding="utf-8")
        git(self.other, "commit", "-a", "--amend", "--no-edit")
        self.push_head(git(self.other, "rev-parse", "HEAD"))
        self.assert_stops(f"origin/{HEAD} {OUTSIDE}")

    def test_extra_commit_after_the_reviewed_tree_stops_the_run(self):
        git(self.other, "reset", "--hard", self.rebased)
        self.push_head(commit(self.other, "extra.txt"))
        self.assert_stops(f"origin/{HEAD} {OUTSIDE}")

    def test_pull_request_without_run_log_entries_is_planned_from_its_head_branch(self):
        git(self.reviewer, "switch", "--detach")
        for log in ([], [entry | {"pr": PR + 1} for entry in self.log]):
            with self.subTest(log=log):
                self.log = log
                code, output = self.run_cleanup()
                self.assertEqual(code, 0, output)
                self.assertEqual(
                    [line.strip() for line in output.splitlines()[1:]],
                    [
                        f"orca worktree rm --worktree {shlex.quote(f'path:{self.author}')}",
                        f"git push origin --delete {HEAD}",
                        f"git branch -D {HEAD}",
                    ],
                )

    def test_uncommitted_file_stops_a_pull_request_without_run_log_entries(self):
        self.log = []
        put(self.author, "new.txt")
        self.assert_stops(f"uncommitted file in {self.author}")


if __name__ == "__main__":
    unittest.main()
