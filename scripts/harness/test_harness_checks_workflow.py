import importlib.util
import io
import re
import unittest
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "harness-checks.yml"
PYPROJECT = ROOT / "pyproject.toml"
QUALITY_GATE = ROOT / "scripts" / "harness" / "quality-gate.py"
PROTECTED_PATHS = ROOT / "scripts" / "harness" / "protected-paths.py"
CHECK_COMMANDS = (
    (
        "uv run --quiet --no-project --python 3.14 --with coverage==7.18.0"
        " -- python3 scripts/harness/run-harness-tests.py --workers 4"
    ),
    "python3 scripts/harness/quality-gate.py --base origin/develop",
    "python3 scripts/harness/run-evals.py",
    "python3 scripts/check-sources-and-questions.py",
    "python3 scripts/harness/rule-scope.py check --rules-dir .agents/rules",
)
TOP_LEVEL_PERMISSIONS = re.compile(r"(?m)^permissions:\n((?:(?:[ \t].*)?\n)*)")
CHECKOUT_STEP = re.compile(r"(?ms)^      - uses: actions/checkout@v7\n(.*?)(?=^      - |^  \S|\Z)")
COVERAGE_REPORT_RUN = re.compile(r"(?m)^        run: .*coverage report.*$")


def load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pyproject_python_version() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    match = re.search(r'^python_version = "([\d.]+)"$', text, re.MULTILINE)
    if match is None:
        raise ValueError("pyproject.toml has no python_version")
    return match.group(1)


class HarnessChecksWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_harness_workflow_runs_on_pull_requests_to_develop_and_main(self):
        self.assertRegex(self.text, r"(?m)^  pull_request:\n    branches: \[develop, main\]$")

    def test_harness_workflow_runs_on_pushes_to_develop_and_main(self):
        self.assertRegex(self.text, r"(?m)^  push:\n    branches: \[develop, main\]$")

    def test_harness_workflow_can_be_started_manually(self):
        self.assertRegex(self.text, r"(?m)^  workflow_dispatch:$")

    def assert_read_only_permissions(self, text: str) -> None:
        match = TOP_LEVEL_PERMISSIONS.search(text)
        if match is None:
            self.fail("no top-level permissions block")
        lines = [line.strip() for line in match.group(1).splitlines() if line.strip()]
        self.assertEqual(lines, ["contents: read"])
        self.assertEqual(text.count("permissions:"), 1)

    def assert_checkout_keeps_no_credentials(self, text: str) -> None:
        steps = CHECKOUT_STEP.findall(text)
        self.assertEqual(len(steps), text.count("actions/checkout"))
        self.assertEqual(len(steps), 2)
        for step in steps:
            self.assertRegex(step, r"(?m)^          persist-credentials: false$")

    def test_harness_workflow_has_read_only_permissions(self):
        self.assert_read_only_permissions(self.text)

    def test_mutated_top_level_permissions_fail_the_permissions_check(self):
        mutated = self.text.replace(
            "permissions:\n  contents: read\n",
            "permissions:\n  contents: read\n  pull-requests: write\n",
            1,
        )
        self.assertNotEqual(mutated, self.text)
        with self.assertRaises(AssertionError):
            self.assert_read_only_permissions(mutated)

    def test_mutated_job_permissions_fail_the_permissions_check(self):
        mutated = self.text.replace(
            "    timeout-minutes: 20\n",
            "    timeout-minutes: 20\n    permissions:\n      contents: write\n",
            1,
        )
        self.assertNotEqual(mutated, self.text)
        with self.assertRaises(AssertionError):
            self.assert_read_only_permissions(mutated)

    def test_harness_workflow_checkout_does_not_persist_credentials(self):
        self.assert_checkout_keeps_no_credentials(self.text)

    def test_mutated_checkout_without_persist_credentials_fails_the_check(self):
        kept = "          persist-credentials: false\n"
        first, second, third = self.text.split(kept)
        for mutated in (first + second + kept + third, first + kept + second + third):
            with self.subTest(mutated=mutated), self.assertRaises(AssertionError):
                self.assert_checkout_keeps_no_credentials(mutated)

    def test_harness_workflow_does_not_use_pull_request_target(self):
        self.assertNotIn("pull_request_target", self.text)

    def test_harness_workflow_interpolates_only_the_postgres_secret(self):
        self.assertEqual(self.text.count("${{"), 1)
        self.assertEqual(self.text.count("${{ secrets.POSTGRES_CI_PASSWORD }}"), 1)

    def test_harness_workflow_reads_no_secret_except_the_postgres_password(self):
        self.assertEqual(self.text.count("secrets."), 1)
        self.assertIn("${{ secrets.POSTGRES_CI_PASSWORD }}", self.text)
        self.assertNotRegex(self.text, r"run: .*\bgh\b")
        self.assertNotIn(".agent-runs", self.text)
        self.assertNotIn("check-merge-gates", self.text)

    def test_harness_workflow_checks_out_full_history(self):
        self.assertIn("actions/checkout@v7", self.text)
        self.assertIn("fetch-depth: 0", self.text)

    def test_harness_workflow_runs_gate_before_evals_then_source_check(self):
        positions = []
        for command in CHECK_COMMANDS:
            self.assertEqual(self.text.count(command), 1, command)
            positions.append(self.text.index(command))
        self.assertEqual(positions, sorted(positions))

    def test_harness_workflow_source_check_makes_no_network_calls(self):
        self.assertNotIn("--urls", self.text)

    def test_harness_workflow_fails_the_job_on_any_check_failure(self):
        self.assertNotIn("continue-on-error", self.text)

    def assert_coverage_reports_block(self, text: str) -> None:
        lines = COVERAGE_REPORT_RUN.findall(text)
        self.assertEqual(len(lines), 4)
        for line in lines:
            self.assertRegex(line, r'--fail-under=80 --include="[^"]+"$')

    def test_coverage_report_steps_fail_the_job_below_threshold(self):
        self.assert_coverage_reports_block(self.text)

    def test_harness_workflow_pins_python_and_quality_gate_tool_versions(self):
        self.assertIn(f'python-version: "{pyproject_python_version()}"', self.text)
        for tool, version in load_module("quality_gate", QUALITY_GATE).TOOL_VERSIONS.items():
            self.assertIn(f"{tool}=={version}", self.text)


class WorkflowMutationTest(unittest.TestCase):
    def test_silenced_coverage_report_step_fails_the_workflow_tests(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        mutated = text.replace(
            'coverage report --fail-under=80 --include="scripts/*.py"',
            'coverage report --fail-under=80 --include="scripts/*.py" || true',
            1,
        )
        self.assertNotEqual(mutated, text)

        class MutatedWorkflowTest(HarnessChecksWorkflowTest):
            def setUp(self):
                self.text = mutated

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(MutatedWorkflowTest)
        result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
        self.assertFalse(result.wasSuccessful())


class WorkflowApprovalTest(unittest.TestCase):
    def test_workflow_directory_is_approval_only(self):
        approval_only = load_module("protected_paths", PROTECTED_PATHS).APPROVAL_ONLY
        self.assertIn(".github/workflows/", approval_only)


if __name__ == "__main__":
    unittest.main()
