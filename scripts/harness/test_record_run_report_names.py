import json
import runpy
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "record-run-test-support.py"))
COMPLETE_REPORT = SUPPORT["COMPLETE_REPORT"]
dispatch_args = SUPPORT["dispatch_args"]
finish_args = SUPPORT["finish_args"]
read_entries = SUPPORT["read_entries"]
write_report = SUPPORT["write_report"]
run_script = SUPPORT["run_script"]


def named(dispatch_id: str, text: str = COMPLETE_REPORT) -> str:
    return text.replace("**Dispatch:** ctx_1", f"**Dispatch:** {dispatch_id}")


def append_dispatch_record(run_log: Path, worktree: Path, dispatch_id: str) -> None:
    record = {
        "event": "dispatch",
        "pr": 12,
        "dispatch": dispatch_id,
        "branch": "chore/sample",
        "agent": "antigravity",
        "model": "gemini-4-neon",
        "tier": "Normal",
        "worktree": str(worktree),
        "created_on_branch": "chore/sample",
        "report": "",
    }
    with run_log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


class ReportNamesTests(unittest.TestCase):
    worktree: Path
    run_log: Path

    def setUp(self):
        self.worktree, self.run_log = SUPPORT["prepare_linked_case"](self)
        self.assertEqual(run_script(dispatch_args(self.run_log, self.worktree)), (0, ""))

    def finish(self, dispatch_id: str = "ctx_1") -> tuple[int, str]:
        return run_script(finish_args(self.run_log, dispatch_id=dispatch_id))

    def saved_copy(self, dispatch_id: str) -> Path:
        return self.worktree / ".agent-runs" / f"report-{dispatch_id}.md"

    def test_report_that_names_its_dispatch_is_accepted(self):
        write_report(
            self.worktree,
            COMPLETE_REPORT + "\n**Dispatch:** ctx_1\n\n```text\n**Dispatch:** ctx_2\n```\n",
        )
        self.assertEqual(self.finish(), (0, ""))
        self.assertEqual(read_entries(self.run_log)[-1]["report"], "ok")
        self.assertTrue(self.saved_copy("ctx_1").is_file())

    def test_report_that_names_another_dispatch_is_refused(self):
        write_report(self.worktree, named("ctx_2"))
        self.assertEqual(self.finish(), (2, "report.md names ctx_2, not ctx_1\n"))
        write_report(self.worktree, COMPLETE_REPORT + "\n**Dispatch:** ctx_2\n")
        self.assertEqual(self.finish(), (2, "report.md names ctx_1, ctx_2, not ctx_1\n"))
        self.assertEqual(len(read_entries(self.run_log)), 1)

    def test_report_that_names_no_dispatch_is_recorded_as_missing(self):
        variants = {
            "no line": COMPLETE_REPORT.replace("**Dispatch:** ctx_1\n\n", ""),
            "line only in a code block": COMPLETE_REPORT.replace(
                "**Dispatch:** ctx_1", "```text\n**Dispatch:** ctx_1\n```"
            ),
            "placeholder value": COMPLETE_REPORT.replace(
                "**Dispatch:** ctx_1", "**Dispatch:** <id>"
            ),
            "line inside a sentence": COMPLETE_REPORT.replace(
                "**Dispatch:** ctx_1", "The **Dispatch:** ctx_1 is here"
            ),
        }
        for label, text in variants.items():
            with self.subTest(variant=label):
                write_report(self.worktree, text)
                self.assertEqual(self.finish(), (0, ""))
                self.assertEqual(read_entries(self.run_log)[-1]["report"], "missing")
                self.assertFalse(self.saved_copy("ctx_1").exists())
        write_report(self.worktree)
        self.assertEqual(self.finish(), (0, ""))
        self.assertEqual(read_entries(self.run_log)[-1]["report"], "ok")

    def test_early_follow_up_report_is_refused_for_a_dispatch_never_finished(self):
        write_report(self.worktree, named("ctx_2"))
        self.assertEqual(self.finish(), (2, "report.md names ctx_2, not ctx_1\n"))
        self.assertEqual(len(read_entries(self.run_log)), 1)

    def test_early_follow_up_report_is_refused_for_a_dispatch_finished_as_missing(self):
        self.assertEqual(self.finish(), (0, ""))
        write_report(self.worktree, named("ctx_2"))
        self.assertEqual(self.finish(), (2, "report.md names ctx_2, not ctx_1\n"))
        self.assertEqual(read_entries(self.run_log)[-1]["report"], "missing")

    def test_old_report_is_refused_for_a_follow_up_that_wrote_none(self):
        write_report(self.worktree)
        self.assertEqual(self.finish(), (0, ""))
        self.assertEqual(run_script(dispatch_args(self.run_log, self.worktree, "ctx_2")), (0, ""))
        self.assertEqual(self.finish("ctx_2"), (2, "report.md names ctx_1, not ctx_2\n"))

    def test_report_that_is_not_utf_8_is_refused(self):
        (self.worktree / ".agent-runs" / "report.md").write_bytes(b"\xff\xfe\xff")
        code, errors = self.finish()
        self.assertEqual(code, 2)
        self.assertIn("report is not UTF-8", errors)
        self.assertFalse(self.saved_copy("ctx_1").exists())
        self.assertEqual(len(read_entries(self.run_log)), 1)
        write_report(self.worktree)
        self.assertEqual(self.finish(), (0, ""))
        self.assertEqual(read_entries(self.run_log)[-1]["report"], "ok")

    def test_dispatch_id_that_is_not_a_plain_name_is_refused(self):
        for dispatch_id in ("../ctx_1", "ctx 1", "a/b"):
            with self.subTest(dispatch_id=dispatch_id):
                dispatch_code, _ = run_script(
                    dispatch_args(self.run_log, self.worktree, dispatch_id)
                )
                self.assertEqual(dispatch_code, 2)
                append_dispatch_record(self.run_log, self.worktree, dispatch_id)
                finish_code, _ = self.finish(dispatch_id)
                self.assertEqual(finish_code, 2)
                self.assertEqual(read_entries(self.run_log)[-1]["event"], "dispatch")


if __name__ == "__main__":
    unittest.main()
