import json
import runpy
import subprocess  # nosec B404
import sys
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "record-run-test-support.py"))
COMPLETE_REPORT = SUPPORT["COMPLETE_REPORT"]
SCRIPT_PATH = SUPPORT["SCRIPT_PATH"]
dispatch_args = SUPPORT["dispatch_args"]
finish_args = SUPPORT["finish_args"]
git = SUPPORT["git"]
read_entries = SUPPORT["read_entries"]
write_report = SUPPORT["write_report"]


class RecordRunTests(unittest.TestCase):
    setUp = SUPPORT["prepare_case"]

    def test_dispatch_writes_dispatch_json_and_run_log_line(self):
        nested_log = self.root / "logs" / "run-log.jsonl"
        self.assertEqual(self.mod.main(dispatch_args(nested_log, self.worktree)), 0)
        dispatch_file = self.worktree / ".agent-runs" / "dispatch.json"
        self.assertEqual(
            json.loads(dispatch_file.read_text(encoding="utf-8")), {"dispatch": "ctx_1", "pr": 12}
        )
        self.assertEqual(
            read_entries(nested_log),
            [
                {
                    "event": "dispatch",
                    "pr": 12,
                    "dispatch": "ctx_1",
                    "branch": "chore/sample",
                    "agent": "antigravity",
                    "model": "gemini-4-neon",
                    "tier": "Normal",
                    "worktree": str(self.worktree),
                    "created_on_branch": "chore/sample",
                    "detached": False,
                    "report": "",
                }
            ],
        )

    def test_dispatch_without_pr_records_null_and_finish_can_set_pr(self):
        self.assertEqual(self.mod.main(dispatch_args(self.run_log, self.worktree, pr=None)), 0)
        dispatch_file = self.worktree / ".agent-runs" / "dispatch.json"
        self.assertEqual(
            json.loads(dispatch_file.read_text(encoding="utf-8")), {"dispatch": "ctx_1", "pr": None}
        )
        write_report(self.worktree)
        self.assertEqual(self.mod.main(finish_args(self.run_log, pr="42")), 0)
        entries = read_entries(self.run_log)
        self.assertEqual(
            (entries[0]["pr"], entries[1]["pr"], entries[1]["report"]), (None, 42, "ok")
        )

    def test_dispatch_rejects_missing_worktree_path(self):
        missing = self.root / "wt-typo"
        self.assertEqual(self.mod.main(dispatch_args(self.run_log, missing)), 2)
        self.assertFalse(missing.exists())
        self.assertFalse(self.run_log.exists())

    def test_dispatch_and_finish_track_git_worktree_branches(self):
        repo = self.root / "repo"
        repo.mkdir()
        git(repo, "init", "-b", "user/created-branch")
        self.assertEqual(
            self.mod.main(dispatch_args(self.run_log, repo, branch="chore/head-branch")), 0
        )
        git(repo, "checkout", "-b", "chore/head-branch")
        (repo / ".agent-runs" / "report.md").write_text(COMPLETE_REPORT, encoding="utf-8")
        self.assertEqual(self.mod.main(finish_args(self.run_log, approved="true")), 0)
        entries = read_entries(self.run_log)
        self.assertEqual(
            (entries[0]["created_on_branch"], entries[0]["detached"]),
            ("user/created-branch", False),
        )
        self.assertEqual(
            (
                entries[1]["created_on_branch"],
                entries[1]["checked_out_branch"],
                entries[1]["detached"],
                entries[1]["approved"],
                entries[1]["report"],
            ),
            ("user/created-branch", "chore/head-branch", False, True, "ok"),
        )

    def test_detached_worktree_records_null_branch_and_detached_true(self):
        repo = self.root / "detached-repo"
        repo.mkdir()
        git(repo, "init", "-b", "chore/head")
        (repo / "file.txt").write_text("x\n", encoding="utf-8")
        git(repo, "add", "file.txt")
        git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "init")
        git(repo, "checkout", "--detach", "HEAD")
        self.assertEqual(self.mod.main(dispatch_args(self.run_log, repo, branch="chore/head")), 0)
        write_report(repo)
        self.assertEqual(self.mod.main(finish_args(self.run_log)), 0)
        entries = read_entries(self.run_log)
        self.assertEqual((entries[0]["created_on_branch"], entries[0]["detached"]), (None, True))
        self.assertEqual(
            (
                entries[1]["created_on_branch"],
                entries[1]["checked_out_branch"],
                entries[1]["detached"],
                entries[1]["report"],
            ),
            (None, None, True, "ok"),
        )

    def test_run_log_is_append_only_across_dispatches(self):
        wt1, wt2 = self.root / "wt1", self.root / "wt2"
        wt1.mkdir()
        wt2.mkdir()
        self.assertEqual(self.mod.main(dispatch_args(self.run_log, wt1, dispatch_id="ctx_1")), 0)
        first_line = self.run_log.read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(self.mod.main(dispatch_args(self.run_log, wt2, dispatch_id="ctx_2")), 0)
        lines = self.run_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(
            (len(lines), lines[0], json.loads(lines[1])["dispatch"]), (2, first_line, "ctx_2")
        )

    def test_usage_errors_and_broken_checker(self):
        bad = [
            [],
            ["unknown"],
            ["dispatch", "--run-log", str(self.run_log)],
            dispatch_args(self.run_log, self.worktree, pr="0"),
            dispatch_args(self.run_log, self.worktree, dispatch_id=""),
            finish_args(self.run_log, dispatch_id="missing"),
            finish_args(self.run_log, approved="maybe"),
        ]
        for argv in bad:
            self.assertEqual(self.mod.main(argv), 2, msg=f"expected exit 2 for {argv}")
        self.assertEqual(self.mod.main(dispatch_args(self.run_log, self.worktree)), 0)
        self.assertEqual(self.mod.main(finish_args(self.run_log, dispatch_id="unknown")), 2)
        cli = subprocess.run(
            [sys.executable, str(SCRIPT_PATH)], capture_output=True, text=True, check=False
        )  # nosec B603
        self.assertEqual(cli.returncode, 2)
        write_report(self.worktree)
        broken = self.root / "broken-spec-check.py"
        broken.write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
        self.assertEqual(self.mod.main(finish_args(self.run_log), spec_check=broken), 1)
        self.assertEqual(len(self.run_log.read_text(encoding="utf-8").splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
