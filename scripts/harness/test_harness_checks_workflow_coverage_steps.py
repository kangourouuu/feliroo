import re
import subprocess  # nosec B404
import unittest
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "harness-checks.yml"
UV_COVERAGE = "uv run --quiet --no-project --python 3.14 --with coverage==7.18.0"
COMBINE = f"{UV_COVERAGE} -- coverage combine"
RUN_LINE = re.compile(r"(?m)^        run: (.*)$")
TEST_JOB = re.compile(r"(?ms)^  harness-checks:\n(.*?)(?=^  \S|\Z)")
EVIDENCE_JOB = re.compile(r"(?ms)^  code-evidence:\n(.*?)(?=^  \S|\Z)")
EVIDENCE_LINES = (
    "    if: github.event_name == 'pull_request'\n",
    "    timeout-minutes: 15\n",
    "          fetch-depth: 0\n",
    "        run: python3 scripts/harness/check-test-strength.py --base origin/develop\n",
)
HEAD_COMMIT = "        run: git checkout --quiet --detach HEAD^2\n"
USED_ACTION = re.compile(r"(?m)^ +(?:- )?uses: (.*)$")


def tracked_python_files() -> list[PurePosixPath]:
    listing = subprocess.run(  # nosec B603, B607
        ["git", "ls-files", "-z", "--", "*.py"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [PurePosixPath(name) for name in listing.split("\0") if name]


def is_measured(path: PurePosixPath) -> bool:
    support = path.match("test_*.py") or path.name.endswith("-test-support.py")
    return path.parts[0] in ("scripts", "backend") and "fixtures" not in path.parts and not support


def folders_with_tests(files: list[PurePosixPath]) -> set[str]:
    return {str(path.parent) for path in files if path.match("test_*.py")}


def measured_folders(files: list[PurePosixPath]) -> set[str]:
    return {str(path.parent) for path in files if is_measured(path)}


def report_step(folder: str) -> str:
    files = "scripts/*.py" if folder == "scripts" else f"{folder}/*"
    return f'{UV_COVERAGE} -- coverage report --fail-under=80 --include="{files}"'


def is_test_step(command: str, folder: str) -> bool:
    if folder == "scripts/harness":
        pat = rf"^{re.escape(UV_COVERAGE)} -- python3 scripts/harness/run-harness-tests\.py --workers [1-9]\d*$"
        return bool(re.fullmatch(pat, command))
    run = f'coverage run -m unittest discover -s {folder} -p "test_*.py"'
    return command == f"{UV_COVERAGE} -- {run}"


def find_step_problems(text: str, files: list[PurePosixPath]) -> list[str]:
    commands = RUN_LINE.findall("".join(TEST_JOB.findall(text)))
    combined = [i for i, command in enumerate(commands) if command == COMBINE]
    if len(combined) != 1:
        return [f"{len(combined)} combine steps"]
    before, after = commands[: combined[0]], commands[combined[0] + 1 :]
    key = lambda f: "run-harness-tests.py" if f == "scripts/harness" else f"discover -s {f} "
    problems = [
        f"{folder}: tests do not run once under coverage"
        for folder in sorted(folders_with_tests(files))
        if sum(is_test_step(c, folder) for c in before) != 1
        or sum(key(folder) in c or f"discover -s {folder} " in c for c in commands) != 1
    ]
    problems += [
        f"{folder}: no report step that fails under 80%"
        for folder in sorted(measured_folders(files))
        if report_step(folder) not in after
    ]
    return problems


class CoverageStepsTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        self.files = tracked_python_files()

    def assert_change_is_reported(self, old: str, new: str, problem: str) -> None:
        self.assertIn(old, self.text)
        mutated = self.text.replace(old, new, 1)
        self.assertIn(problem, find_step_problems(mutated, self.files))

    def test_every_folder_is_tested_under_coverage_and_reported(self):
        self.assertEqual([], find_step_problems(self.text, self.files))

    def test_top_level_scripts_and_harness_are_measured(self):
        self.assertLessEqual({"scripts", "scripts/harness"}, measured_folders(self.files))

    def test_removing_a_report_step_is_reported(self):
        for folder in ("scripts", "scripts/harness", "backend"):
            with self.subTest(folder=folder):
                step = f"        run: {report_step(folder)}\n"
                problem = f"{folder}: no report step that fails under 80%"
                self.assert_change_is_reported(step, "", problem)

    def test_lowering_the_minimum_is_reported(self):
        for folder in ("scripts", "scripts/harness", "backend"):
            with self.subTest(folder=folder):
                step = report_step(folder)
                lowered = step.replace("--fail-under=80", "--fail-under=79")
                problem = f"{folder}: no report step that fails under 80%"
                self.assert_change_is_reported(step, lowered, problem)

    def test_ignoring_a_failed_report_is_reported(self):
        step = report_step("scripts/harness")
        problem = "scripts/harness: no report step that fails under 80%"
        self.assert_change_is_reported(step, f"{step} || true", problem)

    def test_running_the_tests_without_coverage_is_reported(self):
        snap_old = f"{UV_COVERAGE} -- coverage run -m unittest discover -s scripts/snapshots"
        cases = (
            ("scripts/harness", f"{UV_COVERAGE} -- python3", "python3"),
            ("scripts/snapshots", snap_old, "python3 -m unittest discover -s scripts/snapshots"),
        )
        for folder, old, new in cases:
            with self.subTest(folder=folder):
                self.assert_change_is_reported(
                    old, new, f"{folder}: tests do not run once under coverage"
                )

    def test_running_the_tests_a_second_time_is_reported(self):
        step = f"        run: {COMBINE}\n"
        plain = '        run: python3 -m unittest discover -s scripts/harness -p "test_*.py"\n'
        problem = "scripts/harness: tests do not run once under coverage"
        self.assert_change_is_reported(step, step + plain, problem)

    def test_adding_packages_without_hash_checks_is_reported(self):
        cases = (
            ("scripts/harness", "-- python3 scripts/harness/run-harness-tests.py"),
            ("scripts/snapshots", "-- coverage run -m unittest discover -s scripts/snapshots "),
        )
        for folder, target in cases:
            loose = f"--with-requirements requirements-snapshots.txt {target}"
            problem = f"{folder}: tests do not run once under coverage"
            with self.subTest(folder=folder):
                self.assert_change_is_reported(target, loose, problem)

    def test_removing_the_combine_step_is_reported(self):
        self.assert_change_is_reported(f"        run: {COMBINE}\n", "", "0 combine steps")

    def test_a_report_step_in_another_job_is_reported(self):
        step = f"        run: {report_step('scripts')}\n"
        self.assertIn(step, self.text)
        moved = f"{self.text.replace(step, '', 1)}  another-job:\n    steps:\n{step}"
        problem = "scripts: no report step that fails under 80%"
        self.assertIn(problem, find_step_problems(moved, self.files))

    def test_a_new_folder_without_its_steps_is_reported(self):
        added = ["scripts/added-later/read-page.py", "scripts/added-later/test_read_page.py"]
        files = [*self.files, *(PurePosixPath(name) for name in added)]
        expected = [
            "scripts/added-later: tests do not run once under coverage",
            "scripts/added-later: no report step that fails under 80%",
        ]
        self.assertEqual(expected, find_step_problems(self.text, files))

    def test_a_new_folder_with_only_tests_or_fixtures_needs_no_report_step(self):
        names = ("test_page.py", "page-test-support.py", "fixtures/page.py")
        files = [PurePosixPath(f"scripts/checks/{name}") for name in names]
        self.assertEqual({"scripts/checks"}, folders_with_tests(files))
        self.assertEqual(set(), measured_folders(files))


class CodeEvidenceJobTest(unittest.TestCase):
    def setUp(self):
        self.jobs = EVIDENCE_JOB.findall(WORKFLOW.read_text(encoding="utf-8"))
        self.assertEqual(len(self.jobs), 1)

    def test_the_job_runs_on_pull_requests_only_and_has_a_time_limit(self):
        for line in EVIDENCE_LINES:
            with self.subTest(line=line):
                self.assertEqual(self.jobs[0].count(line), 1)

    def test_the_job_checks_the_head_commit_and_not_the_merge_commit(self):
        checkout = self.jobs[0].index("      - uses: actions/checkout@v7\n")
        self.assertEqual(self.jobs[0].count(HEAD_COMMIT), 1)
        self.assertEqual(self.jobs[0].count("git checkout"), 1)
        self.assertLess(checkout, self.jobs[0].index(HEAD_COMMIT))
        self.assertLess(self.jobs[0].index(HEAD_COMMIT), self.jobs[0].index(EVIDENCE_LINES[-1]))

    def test_the_job_uses_no_other_action(self):
        actions = ["actions/checkout@v7", "actions/setup-python@v7"]
        self.assertEqual(USED_ACTION.findall(self.jobs[0]), actions)


if __name__ == "__main__":
    unittest.main()
