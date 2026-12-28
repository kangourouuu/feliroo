import os
import runpy
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS_DIR / "record-run-test-support.py"))
COMPLETE_REPORT = SUPPORT["COMPLETE_REPORT"]
dispatch_args = SUPPORT["dispatch_args"]
finish_args = SUPPORT["finish_args"]
read_entries = SUPPORT["read_entries"]
write_report = SUPPORT["write_report"]
run_script = SUPPORT["run_script"]
PR = {"number": 12, "headRefName": "chore/sample"}


def report_for(dispatch_id: str, text: str) -> str:
    return COMPLETE_REPORT.replace("**Dispatch:** ctx_1", f"**Dispatch:** {dispatch_id}").replace(
        "All tests pass.", text
    )


class SavedReportsTests(unittest.TestCase):
    worktree: Path
    run_log: Path

    def setUp(self):
        self.worktree, self.run_log = SUPPORT["prepare_linked_case"](self)
        self.assertEqual(run_script(dispatch_args(self.run_log, self.worktree)), (0, ""))
        self.check_reports = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))[
            "check_reports"
        ]

    def copy_of(self, dispatch_id: str) -> Path:
        return self.worktree / ".agent-runs" / f"report-{dispatch_id}.md"

    def gate_eight(self) -> tuple[bool, str]:
        return self.check_reports(PR, read_entries(self.run_log))

    def test_second_finish_with_a_pr_keeps_the_first_copy(self):
        write_report(self.worktree)
        self.assertEqual(run_script(finish_args(self.run_log)), (0, ""))
        self.assertTrue(self.copy_of("ctx_1").is_file())
        write_report(self.worktree, COMPLETE_REPORT.replace("All tests pass.", "Second run."))
        self.assertEqual(run_script(finish_args(self.run_log, pr="12")), (0, ""))
        self.assertEqual(read_entries(self.run_log)[-1]["report"], "ok")
        self.assertEqual(self.copy_of("ctx_1").read_text(encoding="utf-8"), COMPLETE_REPORT)

    def test_second_finish_after_a_follow_up_keeps_both_reports(self):
        write_report(self.worktree)
        self.assertEqual(run_script(finish_args(self.run_log)), (0, ""))
        self.assertEqual(run_script(dispatch_args(self.run_log, self.worktree, "ctx_2")), (0, ""))
        write_report(self.worktree, report_for("ctx_2", "Follow-up passed."))
        self.assertEqual(run_script(finish_args(self.run_log, "ctx_2", pr="12")), (0, ""))
        self.assertEqual(run_script(finish_args(self.run_log, "ctx_1", pr="12")), (0, ""))
        entries = read_entries(self.run_log)
        self.assertEqual((entries[-2]["report"], entries[-1]["report"]), ("ok", "ok"))
        self.assertEqual(
            (
                self.copy_of("ctx_1").read_text(encoding="utf-8"),
                self.copy_of("ctx_2").read_text(encoding="utf-8"),
            ),
            (COMPLETE_REPORT, report_for("ctx_2", "Follow-up passed.")),
        )
        self.assertEqual(self.gate_eight(), (True, "2 dispatches ok"))

    def test_early_follow_up_report_is_not_saved_for_a_dispatch_finished_as_missing(self):
        self.assertEqual(run_script(finish_args(self.run_log, pr="12")), (0, ""))
        write_report(self.worktree, report_for("ctx_2", "Early follow-up."))
        self.assertEqual(run_script(dispatch_args(self.run_log, self.worktree, "ctx_2")), (0, ""))
        write_report(self.worktree, report_for("ctx_2", "Follow-up passed."))
        self.assertEqual(run_script(finish_args(self.run_log, "ctx_2", pr="12")), (0, ""))
        self.assertFalse(self.copy_of("ctx_1").exists())
        self.assertTrue(self.copy_of("ctx_2").is_file())
        passed, reason = self.gate_eight()
        self.assertFalse(passed)
        self.assertIn("ctx_1", reason)

    def test_report_written_before_its_dispatch_is_recorded_fails_gate_eight(self):
        write_report(self.worktree)
        report = self.worktree / ".agent-runs" / "report.md"
        marker = self.worktree / ".agent-runs" / "dispatch.json"
        earlier = marker.stat().st_mtime_ns - 1_000_000_000
        os.utime(report, ns=(earlier, earlier))
        self.assertEqual(run_script(finish_args(self.run_log, pr="12")), (0, ""))
        self.assertEqual(read_entries(self.run_log)[-1]["report"], "missing")
        self.assertFalse(self.copy_of("ctx_1").exists())
        passed, reason = self.gate_eight()
        self.assertFalse(passed)
        self.assertIn("ctx_1", reason)


if __name__ == "__main__":
    unittest.main()
