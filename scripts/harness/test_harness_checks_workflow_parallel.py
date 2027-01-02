import re
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "harness-checks.yml"
UV_COVERAGE = "uv run --quiet --no-project --python 3.14 --with coverage==7.18.0 --"
HARNESS_TEST_STEP = re.compile(
    rf"^{re.escape(UV_COVERAGE)} python3 scripts/harness/run-harness-tests\.py --workers ([2-9]|\d{{2,}})$"
)
SNAPSHOT_TEST_STEP = (
    f'{UV_COVERAGE} coverage run -m unittest discover -s scripts/snapshots -p "test_*.py"'
)
HARNESS_JOB = re.compile(r"(?ms)^  harness-checks:\n(.*?)(?=^  \S|\Z)")
STEP_HEADER = re.compile(r"(?m)^      - name: (.+)$")
HARNESS_RUN_STEP = re.compile(r"(?m)^      - name: Unit tests for the harness\n        run: (.+)$")


class ParallelWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_parallel_harness_step_timeout_order_and_snapshot_step(self):
        jobs = HARNESS_JOB.findall(self.text)
        self.assertEqual(len(jobs), 1)
        self.assertIn("    runs-on: ubuntu-latest\n", jobs[0])
        self.assertIn("    timeout-minutes: 20\n", jobs[0])
        runs = HARNESS_RUN_STEP.findall(jobs[0])
        self.assertEqual(len(runs), 1)
        self.assertRegex(runs[0], HARNESS_TEST_STEP)
        self.assertNotIn("|| true", runs[0])
        self.assertNotIn("continue-on-error", jobs[0])
        self.assertEqual(jobs[0].count(f"        run: {SNAPSHOT_TEST_STEP}\n"), 1)
        names = STEP_HEADER.findall(jobs[0])
        self.assertEqual(len(names), 19)
        self.assertEqual(
            names[4:8],
            [
                "Unit tests for the harness",
                "Unit tests for the snapshot scripts",
                "Backend unit tests under coverage",
                "Combine the coverage data",
            ],
        )
        self.assertEqual(names[12], "Quality gate against develop")
        self.assertEqual(names[15], "Rule caps")

    def test_mutated_workflows_fail_the_parallel_checks(self):
        text = self.text
        command = HARNESS_RUN_STEP.findall(text)[0]
        self.assertRegex(command, HARNESS_TEST_STEP)
        snap = f"      - name: Unit tests for the snapshot scripts\n        run: {SNAPSHOT_TEST_STEP}\n"
        h_step = f"      - name: Unit tests for the harness\n        run: {command}\n"
        for old, new in (
            ("  harness-checks:\n", "  renamed-job:\n"),
            ("    timeout-minutes: 20\n", "    timeout-minutes: 10\n"),
            (command, f"{command} || true"),
            (command, re.sub(r"--workers \d+", "--workers 1", command)),
            (command, f"python3 {command.split(' python3 ', 1)[1]}"),
            (command, SNAPSHOT_TEST_STEP.replace("scripts/snapshots", "scripts/harness")),
            (h_step + snap, snap + h_step),
        ):
            case = ParallelWorkflowTest(
                "test_parallel_harness_step_timeout_order_and_snapshot_step"
            )
            case.text = text.replace(old, new, 1)
            self.assertNotEqual(case.text, text)
            with self.assertRaises(AssertionError):
                case.test_parallel_harness_step_timeout_order_and_snapshot_step()


if __name__ == "__main__":
    unittest.main()
