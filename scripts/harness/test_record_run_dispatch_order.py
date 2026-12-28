import json
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "record-run.py"
SUPPORT = runpy.run_path(str(HARNESS_DIR / "record-run-test-support.py"))
COMPLETE_REPORT = SUPPORT["COMPLETE_REPORT"]
dispatch_args = SUPPORT["dispatch_args"]
finish_args = SUPPORT["finish_args"]
read_entries = SUPPORT["read_entries"]


def run_cli(argv):
    return subprocess.run(  # nosec B603
        [sys.executable, str(SCRIPT_PATH), *argv],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


class DispatchOrderTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name)
        self.run_log = self.root / "run-log.jsonl"
        self.worktree = self.root / "linked"
        self.worktree.mkdir()

    def dispatch(self, dispatch_id="ctx_1", pr=None, worktree=None):
        return run_cli(
            dispatch_args(self.run_log, worktree or self.worktree, dispatch_id=dispatch_id, pr=pr)
        )

    def finish(self, dispatch_id="ctx_1"):
        return run_cli(finish_args(self.run_log, dispatch_id=dispatch_id))

    def stop(self, dispatch_id="ctx_1"):
        return run_cli(
            [
                "stop",
                "--run-log",
                str(self.run_log),
                "--dispatch",
                dispatch_id,
                "--reason",
                "no fresh report",
            ]
        )

    def write_report(self):
        (self.worktree / ".agent-runs" / "report.md").write_text(COMPLETE_REPORT, encoding="utf-8")

    def state(self):
        runs_dir = self.worktree / ".agent-runs"
        files = {path.name: path.read_bytes() for path in sorted(runs_dir.iterdir())}
        log = self.run_log.read_bytes() if self.run_log.exists() else None
        return log, files

    def test_dispatch_is_refused_while_the_earlier_one_is_open(self):
        self.assertEqual(self.dispatch("ctx_1").returncode, 0)
        self.write_report()
        before = self.state()
        refused = self.dispatch("ctx_2")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("ctx_1", refused.stderr)
        self.assertEqual(self.state(), before)

    def test_dispatch_id_already_in_the_run_log_is_refused(self):
        self.assertEqual(self.dispatch("ctx_1").returncode, 0)
        self.write_report()
        before = self.state()
        refused = self.dispatch("ctx_1", pr="12")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("already in the run log", refused.stderr)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.finish("ctx_1").returncode, 0)
        before = self.state()
        again = self.dispatch("ctx_1", pr="12")
        self.assertEqual(again.returncode, 2)
        self.assertIn("already in the run log", again.stderr)
        self.assertEqual(self.state(), before)

    def test_dispatch_before_the_worktree_exists_says_to_start_the_worker_first(self):
        missing = self.root / "wt-typo"
        result = self.dispatch("ctx_1", worktree=missing)
        self.assertEqual(result.returncode, 2)
        self.assertIn(str(missing), result.stderr)
        self.assertIn("start the worker first", result.stderr)
        self.assertFalse(self.run_log.exists())

    def test_unreadable_run_log_refuses_the_dispatch(self):
        self.run_log.write_text("{broken\n", encoding="utf-8")
        result = self.dispatch("ctx_1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid run log json", result.stderr)
        self.assertEqual(self.run_log.read_text(encoding="utf-8"), "{broken\n")
        self.assertFalse((self.worktree / ".agent-runs").exists())

    def test_dispatch_after_a_finished_or_stopped_one_is_accepted(self):
        self.assertEqual(self.dispatch("ctx_1").returncode, 0)
        self.write_report()
        self.assertEqual(self.finish("ctx_1").returncode, 0)
        self.assertEqual(self.dispatch("ctx_2").returncode, 0)
        self.assertEqual(self.stop("ctx_2").returncode, 0)
        self.assertEqual(self.dispatch("ctx_3").returncode, 0)
        self.assertEqual(
            [(entry["event"], entry["dispatch"]) for entry in read_entries(self.run_log)],
            [
                ("dispatch", "ctx_1"),
                ("finish", "ctx_1"),
                ("dispatch", "ctx_2"),
                ("stop", "ctx_2"),
                ("dispatch", "ctx_3"),
            ],
        )

    def test_run_log_line_that_is_not_an_object_is_skipped(self):
        self.run_log.write_text("[]\n", encoding="utf-8")
        self.assertEqual(self.dispatch("ctx_1").returncode, 0)
        entries = read_entries(self.run_log)
        self.assertEqual(len(entries), 2)
        self.assertEqual((entries[1]["event"], entries[1]["dispatch"]), ("dispatch", "ctx_1"))

    def test_blank_line_in_the_run_log_does_not_refuse_the_next_dispatch(self):
        self.assertEqual(self.dispatch("ctx_1").returncode, 0)
        with self.run_log.open("a", encoding="utf-8") as handle:
            handle.write("\n")
        self.assertEqual(self.stop("ctx_1").returncode, 0)
        result = self.dispatch("ctx_2")
        self.assertEqual(result.returncode, 0, result.stderr)
        entries = [
            json.loads(line)
            for line in self.run_log.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(
            [(entry["event"], entry["dispatch"]) for entry in entries],
            [("dispatch", "ctx_1"), ("stop", "ctx_1"), ("dispatch", "ctx_2")],
        )

    def test_marker_that_names_no_dispatch_does_not_stop_the_next_one(self):
        for index, marker in enumerate(("{", "[]", "{}"), start=1):
            with self.subTest(marker=marker):
                worktree = self.root / f"wt-{index}"
                (worktree / ".agent-runs").mkdir(parents=True)
                (worktree / ".agent-runs" / "dispatch.json").write_text(marker, encoding="utf-8")
                run_log = self.root / f"log-{index}.jsonl"
                result = run_cli(dispatch_args(run_log, worktree, pr=None))
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
