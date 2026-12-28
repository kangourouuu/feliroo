import json
import os
import runpy
import unittest
from pathlib import Path
from typing import Any

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "cleanup" / "cleanup-test-case.py"
CleanupTestCase: Any = runpy.run_path(str(FIXTURE_PATH))["CleanupTestCase"]
INPUTS = runpy.run_path(str(Path(__file__).with_name("cleanup-inputs.py")))
RULE = "chore/rules-from-pr-12"


def record(event, pr, dispatch, worktree, branch=RULE, created="user/rule-run", **extra):
    return {
        "event": event,
        "pr": pr,
        "dispatch": dispatch,
        "worktree": worktree,
        "branch": branch,
        "created_on_branch": created,
    } | extra


class RunLogSelectionTests(CleanupTestCase):
    def read_log(self, lines):
        run_log = self.root / "run-log.jsonl"
        run_log.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        return INPUTS["read_run_log"](run_log, 12)

    def test_read_run_log_selects_only_finished_no_pr_rule_runs(self):
        rule_path = str(self.root / "rule")
        rule = os.path.realpath(rule_path)
        cases = {
            "finish": (
                [
                    record("dispatch", None, "a", rule_path),
                    record(
                        "finish",
                        None,
                        "a",
                        rule_path,
                        checked_out_branch="user/rule-run",
                    ),
                ],
                ({rule}, {"user/rule-run"}),
            ),
            "stop": (
                [
                    record("dispatch", None, "a", rule_path),
                    record("stop", None, "a", rule_path),
                ],
                ({rule}, {"user/rule-run"}),
            ),
            "checked out branch differs from the created one": (
                [
                    record("dispatch", None, "a", rule_path),
                    record(
                        "finish",
                        None,
                        "a",
                        rule_path,
                        checked_out_branch="user/checkout",
                    ),
                ],
                ({rule}, {"user/rule-run", "user/checkout"}),
            ),
            "running": ([record("dispatch", None, "a", rule_path)], (set(), set())),
            "other branch": (
                [
                    record("dispatch", None, "a", rule_path, branch="chore/other"),
                    record("finish", None, "a", rule_path, branch="chore/other"),
                ],
                (set(), set()),
            ),
            "pr opened after dispatch": (
                [
                    record("dispatch", None, "a", rule_path),
                    record("finish", 13, "a", rule_path),
                ],
                (set(), set()),
            ),
            "pr line between two no-PR lines of the same dispatch": (
                [
                    record("dispatch", None, "a", rule_path),
                    record("finish", 12, "a", rule_path),
                    record("stop", None, "a", rule_path, created="user/stop"),
                ],
                ({rule}, {"user/rule-run"}),
            ),
            "running follow-up in the same worktree": (
                [
                    record("dispatch", None, "a", rule_path),
                    record("finish", None, "a", rule_path),
                    record("dispatch", None, "b", rule_path),
                ],
                (set(), set()),
            ),
            "other pr dispatch in the same worktree": (
                [
                    record("dispatch", None, "a", rule_path),
                    record("finish", None, "a", rule_path),
                    record("dispatch", 13, "b", rule_path),
                    record("finish", 13, "b", rule_path),
                ],
                (set(), set()),
            ),
            "entry of the merged pr": (
                [record("dispatch", 12, "c", str(self.root / "other"), created="user/other")],
                ({os.path.realpath(self.root / "other")}, {"user/other"}),
            ),
        }
        for name, (lines, expected) in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.read_log(lines), expected)

    def test_read_run_log_stops_on_bad_no_pr_shape(self):
        bad = [
            record("finish", None, "a", "relative", checked_out_branch="user/rule-run"),
            record("finish", None, "a", str(self.root / "rule"), checked_out_branch=5),
        ]
        for line in bad:
            with self.subTest(worktree=line["worktree"]):
                with self.assertRaises(INPUTS["StopCleanup"]) as caught:
                    self.read_log([record("dispatch", None, "a", line["worktree"]), line])
                self.assertIn("unexpected shape", str(caught.exception))

    def test_read_run_log_keeps_the_shape_checks_for_the_merged_pr(self):
        with self.assertRaises(INPUTS["StopCleanup"]) as caught:
            self.read_log([record("dispatch", 12, "c", "relative", created="user/other")])
        self.assertIn("unexpected shape", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
