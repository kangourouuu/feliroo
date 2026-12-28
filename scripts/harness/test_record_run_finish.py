import json
import runpy
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "record-run-test-support.py"))
COMPLETE_REPORT = SUPPORT["COMPLETE_REPORT"]
INCOMPLETE_REPORT = SUPPORT["INCOMPLETE_REPORT"]
dispatch_args = SUPPORT["dispatch_args"]
finish_args = SUPPORT["finish_args"]
read_entries = SUPPORT["read_entries"]
write_report = SUPPORT["write_report"]


class RecordRunTests(unittest.TestCase):
    setUp = SUPPORT["prepare_case"]

    def test_finish_with_complete_report_records_ok(self):
        self.assertEqual(self.mod.main(dispatch_args(self.run_log, self.worktree)), 0)
        first_line = self.run_log.read_text(encoding="utf-8").splitlines()[0]
        (self.worktree / ".agent-runs" / "report.md").write_text(COMPLETE_REPORT, encoding="utf-8")
        self.assertEqual(self.mod.main(finish_args(self.run_log)), 0)
        lines = self.run_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], first_line)
        entry = json.loads(lines[1])
        self.assertEqual(
            {
                k: entry[k]
                for k in (
                    "event",
                    "pr",
                    "dispatch",
                    "outcome",
                    "verdict",
                    "reviewed_commit",
                    "approved",
                    "report",
                )
            },
            {
                "event": "finish",
                "pr": 12,
                "dispatch": "ctx_1",
                "outcome": "succeeded",
                "verdict": "PASS",
                "reviewed_commit": "deadbeef",
                "approved": None,
                "report": "ok",
            },
        )

    def test_finish_with_missing_or_stale_report_records_missing(self):
        self.assertEqual(
            self.mod.main(dispatch_args(self.run_log, self.worktree, dispatch_id="ctx_1")), 0
        )
        self.assertEqual(
            self.mod.main(
                finish_args(
                    self.run_log,
                    dispatch_id="ctx_1",
                    outcome="failed",
                    verdict="",
                    reviewed_commit="",
                    approved="false",
                )
            ),
            0,
        )
        (self.worktree / ".agent-runs" / "report.md").write_text(
            COMPLETE_REPORT.replace("**Dispatch:** ctx_1", "**Dispatch:** ctx_2"), encoding="utf-8"
        )
        self.assertEqual(
            self.mod.main(dispatch_args(self.run_log, self.worktree, dispatch_id="ctx_2")), 0
        )
        self.assertEqual(
            self.mod.main(
                finish_args(
                    self.run_log,
                    dispatch_id="ctx_2",
                    outcome="failed",
                    verdict="",
                    reviewed_commit="",
                )
            ),
            0,
        )
        entries = read_entries(self.run_log)
        self.assertEqual(
            (entries[1]["report"], entries[1]["approved"], entries[3]["report"]),
            ("missing", False, "missing"),
        )

    def test_finish_with_incomplete_report_records_missing_items(self):
        self.assertEqual(self.mod.main(dispatch_args(self.run_log, self.worktree)), 0)
        (self.worktree / ".agent-runs" / "report.md").write_text(
            INCOMPLETE_REPORT, encoding="utf-8"
        )
        self.assertEqual(self.mod.main(finish_args(self.run_log, verdict="CHANGES NEEDED")), 0)
        self.assertEqual(
            read_entries(self.run_log)[1]["report"],
            ["missing subsection: ### Evidence", "missing status: **Status:**"],
        )


if __name__ == "__main__":
    unittest.main()
