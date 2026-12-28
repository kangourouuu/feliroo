import runpy
import shlex
import unittest
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cleanup" / "cleanup-test-case.py"
fixture = runpy.run_path(str(FIXTURE_PATH))
CleanupTestCase: Any = fixture["CleanupTestCase"]
put = fixture["put"]
RULE = "chore/rules-from-pr-12"
RUN = "user/rule-run"


class NoPrRuleRunTests(CleanupTestCase):
    def setUp(self):
        super().setUp()
        self.rule = self.add_worktree("rule", RUN)
        self.log = []

    def started(self, name="rule", pr=None, branch=RULE, created=RUN):
        return self.entry(name, created, pr=pr, branch=branch)

    def closed(self, name="rule", event="finish", pr=None, branch=RULE, created=RUN, **extra):
        return self.entry(name, created, pr=pr, event=event, branch=branch, **extra)

    def assert_removed(self, path):
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertIn(f"orca worktree rm --worktree {shlex.quote(f'path:{path}')}", output)
        self.assertIn(f"git branch -D {RUN}", output)

    def assert_kept(self):
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertNotIn(f"path:{self.rule}", output)
        self.assertNotIn(f"git branch -D {RUN}", output)
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertTrue(self.rule.exists())
        self.assertIn(RUN, self.branches(self.repo))

    def test_finished_no_pr_rule_run_removes_its_worktree_and_branch(self):
        self.log = [self.started(), self.closed(checked_out_branch=RUN)]
        self.assert_removed(self.rule)

    def test_stop_with_no_pr_is_selected(self):
        self.log = [self.started(), self.closed(event="stop", reason="stopped")]
        self.assert_removed(self.rule)

    def test_dirty_no_pr_rule_worktree_stops_the_run(self):
        self.log = [self.started(), self.closed(checked_out_branch=RUN)]
        put(self.rule, "dirty.txt")
        self.assert_stops(f"uncommitted file in {self.rule}")

    def test_rule_run_that_opened_a_pr_is_not_selected(self):
        self.log = [self.started(), self.closed(pr=13, checked_out_branch=RUN)]
        self.assert_kept()

    def test_stop_after_a_pr_finish_is_not_selected(self):
        self.log = [
            self.started(),
            self.closed(pr=13, checked_out_branch=RUN),
            self.closed(event="stop", reason="stopped"),
        ]
        self.assert_kept()

    def test_running_no_pr_rule_run_is_not_selected(self):
        self.log = [self.started()]
        self.assert_kept()

    def test_finished_run_sharing_a_worktree_with_a_running_follow_up_is_not_selected(self):
        follow_up = self.started() | {"dispatch": "ctx_follow"}
        self.log = [self.started(), self.closed(checked_out_branch=RUN), follow_up]
        self.assert_kept()

    def test_running_worker_on_the_same_branch_in_another_worktree_is_not_removed(self):
        running = self.add_worktree("running", RULE)
        self.log = [
            self.started("gone", created="user/gone"),
            self.closed("gone", created="user/gone", checked_out_branch=RULE),
            self.started("running", created=RULE),
        ]
        code, output = self.run_cleanup()
        self.assertEqual(code, 0, output)
        self.assertNotIn(f"path:{running}", output)
        self.assertNotIn(f"git branch -D {RULE}", output)
        code, output = self.run_cleanup("--apply")
        self.assertEqual(code, 0, output)
        self.assertTrue(running.exists())
        self.assertIn(RULE, self.branches(self.repo))

    def test_no_pr_run_on_another_branch_is_not_selected(self):
        self.log = [
            self.started(branch="chore/other"),
            self.closed(branch="chore/other", checked_out_branch=RUN),
        ]
        self.assert_kept()

    def test_stopped_run_with_a_running_worker_on_its_created_branch_keeps_the_worker(self):
        self.log = [
            self.started("gone", created=RUN),
            self.closed("gone", event="stop", reason="stopped", created=RUN),
            self.started(),
        ]
        self.assert_kept()


if __name__ == "__main__":
    unittest.main()
