import json
import runpy
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
PR = json.loads((HARNESS_DIR / "fixtures/merge-gates/pr-view.json").read_text(encoding="utf-8"))
PR_83 = PR | {"number": 83}
WAIVED = ("ctx_063665bb287a", "ctx_cb99ab085f5f", "ctx_e3bf3cc9ba13")


def record(**fields) -> dict:
    matching = {"pr": PR["number"], "branch": PR["headRefName"], "dispatch": "ctx_1"}
    return {"event": "finish"} | matching | fields


def finished_run(pr: int, report: str) -> list[dict]:
    return [record(event="dispatch", pr=None, report=""), record(pr=pr, report=report)]


def stopped(**fields) -> dict:
    return record(event="stop", report="stopped", reason="quota ran out") | fields


def missing_report(number: int, dispatch: str) -> list[dict]:
    fields = {"pr": number, "dispatch": dispatch}
    return [record(event="dispatch", report="", **fields), record(report="missing", **fields)]


class DispatchRecordTest(unittest.TestCase):
    def setUp(self):
        module = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))
        self.check, self.gate_reports = module["check_reports"], module["gate_reports"]

    def assert_no_record(self, run_log: list[dict]) -> None:
        passed, reason = self.check(PR, run_log)
        self.assertFalse(passed, reason)
        self.assertIn("record-run.py", reason)

    def test_empty_run_log_fails_and_names_the_recorder(self):
        self.assert_no_record([])

    def test_record_for_another_pr_on_the_same_branch_name_fails(self):
        self.assert_no_record([record(pr=PR["number"] + 1, report="ok")])

    def test_record_without_a_pr_on_another_branch_fails(self):
        self.assert_no_record([record(pr=None, branch="chore/other", report="ok")])

    def test_record_matched_by_pr_number_passes(self):
        self.assertTrue(self.check(PR, [record(branch="chore/other", report="ok")])[0])

    def test_record_without_a_pr_matched_by_branch_passes(self):
        self.assertTrue(self.check(PR, [record(pr=None, report="ok")])[0])

    def test_finished_run_of_another_pr_on_the_same_branch_name_fails(self):
        for report in ("ok", "missing"):
            with self.subTest(report=report):
                self.assert_no_record(finished_run(PR["number"] + 1, report))

    def test_finished_run_of_this_pr_passes(self):
        self.assertTrue(self.check(PR, finished_run(PR["number"], "ok"))[0])

    def test_unfinished_run_without_a_pr_is_matched_by_branch(self):
        passed, reason = self.check(PR, [record(pr=None, report="")])
        self.assertFalse(passed)
        self.assertIn("ctx_1", reason)

    def test_matched_record_with_a_missing_report_still_fails(self):
        for report in ("", "missing"):
            with self.subTest(report=report):
                passed, reason = self.check(PR, [record(report=report)])
                self.assertFalse(passed)
                self.assertIn("ctx_1", reason)

    def assert_refused(self, run_log: list[dict], value: str) -> None:
        passed, reason = self.check(PR, run_log)
        self.assertFalse(passed, reason)
        self.assertIn("ctx_1", reason)
        self.assertIn(value, reason)

    def test_finished_and_stopped_dispatches_pass_together(self):
        started = record(event="dispatch", report="")
        run_log = [started, stopped(), started | {"dispatch": "ctx_2"}]
        run_log.append(record(dispatch="ctx_2", report="ok"))
        passed, reason = self.check(PR, run_log)
        self.assertTrue(passed, reason)

    def test_dispatch_without_a_later_record_fails(self):
        for report in ("", "ok"):
            with self.subTest(report=report):
                self.assert_refused([record(event="dispatch", report=report)], repr(report))

    def test_dispatch_started_again_after_a_stop_fails(self):
        self.assert_refused([stopped(), record(event="dispatch", report="")], "''")

    def test_finish_without_an_ok_report_fails_after_an_earlier_stop(self):
        self.assert_refused([stopped(), record(report="missing")], "missing")

    def test_stop_without_a_reason_fails(self):
        without_reason = stopped()
        del without_reason["reason"]
        for entry in (stopped(reason=""), stopped(reason="  "), without_reason):
            with self.subTest(entry=entry):
                self.assert_refused([entry], "stopped without a reason")

    def test_one_open_dispatch_fails_beside_a_stopped_one(self):
        other = stopped(dispatch="ctx_2")
        passed, reason = self.check(PR, [other, record(event="dispatch", report="")])
        self.assertFalse(passed)
        self.assertIn("ctx_1", reason)
        self.assertNotIn("ctx_2", reason)

    def test_waived_dispatch_on_pr_83_passes(self):
        for dispatch in WAIVED:
            with self.subTest(dispatch=dispatch):
                passed, reason = self.check(PR_83, missing_report(83, dispatch))
                self.assertTrue(passed, reason)
                self.assertEqual(reason, "1 dispatches ok")

    def test_waived_dispatch_id_on_another_pr_fails(self):
        for dispatch in WAIVED:
            with self.subTest(dispatch=dispatch):
                passed, reason = self.check(PR | {"number": 84}, missing_report(84, dispatch))
                self.assertFalse(passed, reason)
                self.assertIn(dispatch, reason)

    def test_unwaived_missing_dispatch_on_pr_83_fails(self):
        passed, reason = self.check(PR_83, missing_report(83, "ctx_open"))
        self.assertFalse(passed, reason)
        self.assertIn("ctx_open", reason)

    def test_waiver_does_not_cover_an_unwaived_dispatch_beside_it(self):
        run_log = missing_report(83, WAIVED[0]) + missing_report(83, "ctx_open")
        passed, reason = self.check(PR_83, run_log)
        self.assertFalse(passed, reason)
        self.assertIn("ctx_open", reason)
        self.assertNotIn(WAIVED[0], reason)

    def test_waiver_with_an_empty_reason_is_ignored(self):
        for dispatch in WAIVED:
            for reason_text in ("", "   "):
                with self.subTest(dispatch=dispatch, reason=reason_text):
                    waiver = {(83, dispatch): reason_text}
                    with mock.patch.dict(self.gate_reports["WAIVERS"], waiver):
                        passed, reason = self.check(PR_83, missing_report(83, dispatch))
                    self.assertFalse(passed, reason)
                    self.assertIn(dispatch, reason)


if __name__ == "__main__":
    unittest.main()
