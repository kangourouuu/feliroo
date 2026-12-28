import io
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "harness-checks.yml"
UV_COVERAGE = "uv run --quiet --no-project --python 3.14 --with coverage==7.18.0 --"
HARNESS_TEST_STEP = re.compile(
    rf"^{re.escape(UV_COVERAGE)} python3 scripts/harness/run-harness-tests\.py --workers ([2-9]|\d{{2,}})$"
)
SNAPSHOT_TEST_STEP = (
    f'{UV_COVERAGE} coverage run -m unittest discover -s scripts/snapshots -p "test_*.py"'
)
EXPECTED_STEP_NAMES = (
    "Install uv and the pinned check tools",
    "Install the pinned packages with their hashes",
    "Make the test environment",
    "Install the pinned packages in the test environment",
    "Unit tests for the harness",
    "Unit tests for the snapshot scripts",
    "Combine the coverage data",
    "Coverage of the harness",
    "Coverage of the top-level scripts",
    "Coverage of the snapshot scripts",
    "Quality gate against develop",
    "Eval sets",
    "Sources and questions without network",
    "Rule caps",
)
HARNESS_JOB = re.compile(r"(?ms)^  harness-checks:\n(.*?)(?=^  \S|\Z)")
STEP_HEADER = re.compile(r"(?m)^      - name: (.+)$")
HARNESS_RUN_STEP = re.compile(r"(?m)^      - name: Unit tests for the harness\n        run: (.+)$")


class ParallelWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_harness_checks_job_and_timeout_stay_unchanged(self):
        jobs = HARNESS_JOB.findall(self.text)
        self.assertEqual(len(jobs), 1)
        self.assertIn("    runs-on: ubuntu-latest\n", jobs[0])
        self.assertIn("    timeout-minutes: 20\n", jobs[0])

    def test_harness_unit_test_step_uses_parallel_runner_under_coverage(self):
        jobs = HARNESS_JOB.findall(self.text)
        self.assertEqual(len(jobs), 1)
        runs = HARNESS_RUN_STEP.findall(jobs[0])
        self.assertEqual(len(runs), 1)
        self.assertRegex(runs[0], HARNESS_TEST_STEP)
        self.assertNotIn("|| true", runs[0])
        self.assertNotIn("continue-on-error", jobs[0])

    def test_snapshot_unit_test_step_keeps_single_discovery_run(self):
        jobs = HARNESS_JOB.findall(self.text)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].count(f"        run: {SNAPSHOT_TEST_STEP}\n"), 1)

    def test_harness_checks_steps_keep_their_order(self):
        jobs = HARNESS_JOB.findall(self.text)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(tuple(STEP_HEADER.findall(jobs[0])), EXPECTED_STEP_NAMES)


class ParallelWorkflowMutationTest(unittest.TestCase):
    def assert_mutation_fails(self, mutated: str) -> None:
        class MutatedParallelWorkflowTest(ParallelWorkflowTest):
            def setUp(self):
                self.text = mutated

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(MutatedParallelWorkflowTest)
        result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
        self.assertFalse(result.wasSuccessful())

    def test_mutated_workflows_fail_the_parallel_checks(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        step_match = HARNESS_RUN_STEP.search(text)
        if step_match is None:
            self.fail("harness unit-test step is missing from workflow")
        command = step_match.group(1)
        self.assertRegex(command, HARNESS_TEST_STEP)
        mutations = (
            text.replace("  harness-checks:\n", "  renamed-job:\n", 1),
            text.replace("    timeout-minutes: 20\n", "    timeout-minutes: 10\n", 1),
            text.replace(command, f"{command} || true", 1),
            text.replace(command, re.sub(r"--workers \d+", "--workers 1", command), 1),
            text.replace(command, f"python3 {command.split(' python3 ', 1)[1]}", 1),
            text.replace(
                command,
                f'{UV_COVERAGE} coverage run -m unittest discover -s scripts/harness -p "test_*.py"',
                1,
            ),
            text.replace(
                "      - name: Unit tests for the harness\n"
                f"        run: {command}\n"
                "      - name: Unit tests for the snapshot scripts\n"
                f"        run: {SNAPSHOT_TEST_STEP}\n",
                "      - name: Unit tests for the snapshot scripts\n"
                f"        run: {SNAPSHOT_TEST_STEP}\n"
                "      - name: Unit tests for the harness\n"
                f"        run: {command}\n",
                1,
            ),
        )
        for mutated in mutations:
            with self.subTest(mutated=mutated != text):
                self.assertNotEqual(mutated, text)
                self.assert_mutation_fails(mutated)


if __name__ == "__main__":
    unittest.main()
