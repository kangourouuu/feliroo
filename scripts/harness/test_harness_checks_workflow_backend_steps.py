import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "harness-checks.yml"
RUN_LINE = re.compile(r"(?m)^        run: (.*)$")
UV = "uv run --quiet --no-project --python 3.14 --with coverage==7.18.0 --"
SNAPSHOT_TESTS = f'{UV} coverage run -m unittest discover -s scripts/snapshots -p "test_*.py"'
BACKEND_TESTS = f'{UV} coverage run -m unittest discover -s backend/tests -p "test_*.py"'
COMBINE = f"{UV} coverage combine"
BACKEND_REPORT = f'{UV} coverage report --fail-under=80 --include="backend/*"'
STEPS_IN_ORDER = (
    ("snapshot tests", SNAPSHOT_TESTS),
    ("backend tests", BACKEND_TESTS),
    ("combine", COMBINE),
    ("backend report", BACKEND_REPORT),
)


def find_backend_problems(text: str) -> list[str]:
    commands = RUN_LINE.findall(text)
    problems = [
        f"not there once: {name}"
        for name, command in STEPS_IN_ORDER
        if commands.count(command) != 1
    ]
    if problems:
        return problems
    positions = [commands.index(command) for _, command in STEPS_IN_ORDER]
    return [] if positions == sorted(positions) else ["backend steps out of order"]


class BackendStepsTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_the_backend_tests_and_coverage_run_in_order(self):
        self.assertEqual([], find_backend_problems(self.text))

    def test_removing_the_backend_tests_is_reported(self):
        step = f"        run: {BACKEND_TESTS}\n"
        self.assertIn(step, self.text)
        problem = "not there once: backend tests"
        self.assertIn(problem, find_backend_problems(self.text.replace(step, "", 1)))

    def test_removing_the_backend_report_is_reported(self):
        step = f"        run: {BACKEND_REPORT}\n"
        self.assertIn(step, self.text)
        problem = "not there once: backend report"
        self.assertIn(problem, find_backend_problems(self.text.replace(step, "", 1)))

    def test_lowering_the_backend_minimum_is_reported(self):
        self.assertIn(BACKEND_REPORT, self.text)
        lowered = self.text.replace(
            BACKEND_REPORT, BACKEND_REPORT.replace("--fail-under=80", "--fail-under=79"), 1
        )
        problem = "not there once: backend report"
        self.assertIn(problem, find_backend_problems(lowered))

    def test_the_backend_tests_after_the_combine_step_are_reported(self):
        tests_line = f"        run: {BACKEND_TESTS}\n"
        combine_line = f"        run: {COMBINE}\n"
        moved = self.text.replace(tests_line, "", 1).replace(
            combine_line, combine_line + tests_line, 1
        )
        self.assertIn("backend steps out of order", find_backend_problems(moved))


if __name__ == "__main__":
    unittest.main()
