import contextlib
import io
import runpy
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS_DIR / "record-run-test-support.py"))
dispatch_args = SUPPORT["dispatch_args"]
read_entries = SUPPORT["read_entries"]
REASON = "the worker ran out of quota"


class RecordRunStopTests(unittest.TestCase):
    def setUp(self):
        SUPPORT["prepare_case"](self)

    def dispatch(self, pr="12", dispatch_id="ctx_1"):
        argv = dispatch_args(self.run_log, self.worktree, dispatch_id=dispatch_id, pr=pr)
        self.assertEqual(self.mod.main(argv), 0)

    def stop(self, *extra, dispatch="ctx_1", reason=REASON):
        argv = ["stop", "--run-log", str(self.run_log), "--dispatch", dispatch]
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.mod.main([*argv, "--reason", reason, *extra])
        return code, stderr.getvalue()

    def test_stop_copies_the_dispatch_and_needs_no_report(self):
        self.dispatch()
        self.assertFalse((self.worktree / ".agent-runs" / "report.md").exists())
        self.assertEqual(self.stop(), (0, ""))
        entries = read_entries(self.run_log)
        self.assertEqual(len(entries), 2)
        self.assertEqual(
            entries[1],
            {
                "event": "stop",
                "pr": 12,
                "dispatch": "ctx_1",
                "branch": "chore/sample",
                "agent": "antigravity",
                "model": "gemini-4-neon",
                "tier": "Normal",
                "worktree": str(self.worktree),
                "created_on_branch": "chore/sample",
                "reason": REASON,
                "report": "stopped",
            },
        )

    def test_stop_works_after_the_worktree_is_removed(self):
        self.dispatch()
        (self.worktree / ".agent-runs" / "dispatch.json").unlink()
        (self.worktree / ".agent-runs").rmdir()
        self.worktree.rmdir()
        self.assertEqual(self.stop(), (0, ""))

    def test_given_pr_number_replaces_the_dispatch_value(self):
        for index, recorded in enumerate((None, "12"), start=1):
            with self.subTest(recorded=recorded):
                dispatch_id = f"ctx_{index}"
                self.dispatch(pr=recorded, dispatch_id=dispatch_id)
                self.assertEqual(self.stop("--pr", "34", dispatch=dispatch_id), (0, ""))
                self.assertEqual(read_entries(self.run_log)[-1]["pr"], 34)

    def test_unknown_dispatch_exits_2_and_appends_nothing(self):
        self.dispatch()
        before = self.run_log.read_bytes()
        code, stderr = self.stop(dispatch="ctx_unknown")
        self.assertEqual(code, 2)
        self.assertIn("dispatch not found in run log", stderr)
        self.assertEqual(self.run_log.read_bytes(), before)

    def test_unreadable_run_log_exits_2_and_appends_nothing(self):
        self.run_log.write_text("{broken\n", encoding="utf-8")
        code, stderr = self.stop()
        self.assertEqual(code, 2)
        self.assertIn("invalid run log json", stderr)
        self.assertEqual(self.run_log.read_text(encoding="utf-8"), "{broken\n")

    def test_empty_reason_is_refused(self):
        self.dispatch()
        before = self.run_log.read_bytes()
        for reason in ("", "  "):
            with self.subTest(reason=reason):
                code, stderr = self.stop(reason=reason)
                self.assertEqual(code, 2)
                self.assertIn("value must not be empty", stderr)
                self.assertEqual(self.run_log.read_bytes(), before)

    def test_stopped_dispatch_passes_the_report_gate(self):
        check = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))["check_reports"]
        pr = {"number": 12, "headRefName": "chore/sample"}
        self.dispatch()
        self.assertFalse(check(pr, read_entries(self.run_log))[0])
        self.assertEqual(self.stop(), (0, ""))
        passed, detail = check(pr, read_entries(self.run_log))
        self.assertTrue(passed, detail)


if __name__ == "__main__":
    unittest.main()
