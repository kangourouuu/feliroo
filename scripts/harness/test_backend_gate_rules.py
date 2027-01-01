import re
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path, PurePosixPath
from typing import Any

HARNESS = Path(__file__).resolve().parent
ROOT = HARNESS.parents[1]
fixture = runpy.run_path(str(HARNESS / "fixtures" / "quality-gate" / "quality-gate-test-case.py"))
QualityGateTestCase: Any = fixture["QualityGateTestCase"]
CLEAN = fixture["CLEAN"]
SUPPORT = runpy.run_path(str(HARNESS / "check-test-strength-test-support.py"))
COVERAGE = runpy.run_path(
    str(HARNESS / "test_harness_checks_workflow_coverage_steps.py"), run_name="coverage_steps"
)
WORKFLOW = ROOT / ".github" / "workflows" / "harness-checks.yml"
BACKEND_FILE = "backend/app/user_store.py"
FAIL = "FAIL (exit 1)"
POSTGRES_START = (
    'IMAGE="$(cat backend/db/postgres-image.txt)"; docker run -d --name feliroo-postgres '
    '-e POSTGRES_PASSWORD=$POSTGRES_PASSWORD -p 127.0.0.1:5432:5432 "$IMAGE"; '
    "for attempt in $(seq 1 30); do docker exec feliroo-postgres pg_isready -h 127.0.0.1 "
    "-U postgres && exit 0; sleep 2; done; exit 1"
)
SQL_APPLY = (
    "find backend/db -maxdepth 1 -name '*.sql' | sort | while read -r file; do "
    'docker exec -i feliroo-postgres psql -v ON_ERROR_STOP=1 -U postgres -d postgres < "$file" '
    "|| exit 1; done"
)
PIP_AUDIT = (
    "uvx --from pip-audit==2.10.1 pip-audit -r requirements-snapshots.txt --no-deps "
    "--disable-pip --ignore-vuln CVE-2026-137940"
)
BACKEND_BASE = "def count_names(names):\n    return len(names)\n"
BACKEND_HEAD = "def count_names(names):\n    if names:\n        return len(names)\n    return 0\n"
BACKEND_TEST = (
    "import runpy\nimport unittest\nfrom pathlib import Path\n"
    'APP = Path(__file__).resolve().parents[1] / "app"\n'
    'STORE = runpy.run_path(str(APP / "user_store.py"))\n\n\n'
    "class UserStoreTest(unittest.TestCase):\n"
    '    def test_count_names(self):\n        self.assertEqual(STORE["count_names"](["a"]), 1)\n'
    '        self.assertEqual(STORE["count_names"]([]), 0)\n'
)
COVERAGE_REPORT = SUPPORT["read_sections"]
COVERAGE_LINE = f"{BACKEND_FILE}:2: "


class BackendGateTest(QualityGateTestCase):
    def commands(self, *args):
        calls = []

        def recording_runner(command, cwd, env):
            calls.append(command)
            return self.fake_runner(command, cwd, env)

        self.run_gate(*args, runner=recording_runner)
        return calls

    def tool_targets(self, calls, tool):
        for call in calls:
            if call[0] == "uv" and call[call.index("--") + 1] == tool:
                rest = call[call.index("--") + 1 :]
                return rest[rest.index("--") + 1 :]
        return None

    def test_backend_python_change_is_passed_to_mypy_bandit_and_compileall(self):
        self.commit({BACKEND_FILE: CLEAN})
        calls = self.commands()
        self.assertIn(BACKEND_FILE, self.tool_targets(calls, "mypy") or [])
        self.assertIn(BACKEND_FILE, self.tool_targets(calls, "bandit") or [])
        self.assertIn([sys.executable, "-m", "compileall", "-q", "backend"], calls)

    def test_backend_python_change_passes_lint_types_build_and_security(self):
        self.commit({BACKEND_FILE: CLEAN})
        checks = ("lint", "format", "types", "build", "security", "secrets")
        self.assert_gate(0, dict.fromkeys(checks, "pass"))

    def run_check(self, check, name):
        completed = subprocess.run(  # nosec B603
            [sys.executable, str(HARNESS / "quality-checks.py"), check, name],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )
        return completed.returncode, completed.stdout

    def test_backend_file_of_200_lines_fails_the_line_limit(self):
        self.commit({BACKEND_FILE: CLEAN * 200})
        self.assertEqual(
            self.run_check("line-limit", BACKEND_FILE),
            (1, f"{BACKEND_FILE}:200: line-limit: file has 200 lines; stay under 200\n"),
        )

    def test_backend_comment_fails_the_comments_check(self):
        self.commit({BACKEND_FILE: "count = 1  # note\n"})
        self.assertEqual(
            self.run_check("comments", BACKEND_FILE),
            (
                1,
                f"{BACKEND_FILE}:1: comments: remove the comment; only tool directives are allowed\n",
            ),
        )


class BackendConfigAndWorkflowTest(unittest.TestCase):
    def workflow_runs(self, pattern):
        return re.findall(pattern, WORKFLOW.read_text(encoding="utf-8"))

    def test_mypy_allows_backend_packages_and_scripts_sibling_imports(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        mypy = tomllib.loads(text).get("tool", {}).get("mypy", {})
        self.assertIs(mypy.get("explicit_package_bases"), True)
        self.assertEqual(mypy.get("mypy_path"), ["scripts/harness", "scripts/snapshots", "scripts"])

    def test_backend_source_needs_a_report_step_and_a_test_only_folder_does_not(self):
        measured = COVERAGE["measured_folders"]
        self.assertEqual(measured([PurePosixPath(BACKEND_FILE)]), {"backend/app"})
        self.assertEqual(measured([PurePosixPath("backend/tests/test_user_store.py")]), set())

    def test_postgres_start_step_runs_the_exact_command(self):
        pattern = (
            r"(?m)^      - name: Start PostgreSQL from the image file\n"
            r"        env:\n"
            r"          POSTGRES_PASSWORD: \$\{\{ secrets\.POSTGRES_CI_PASSWORD \}\}\n"
            r"        run: (.*)$"
        )
        self.assertEqual(self.workflow_runs(pattern), [POSTGRES_START])

    def test_sql_apply_step_runs_the_exact_command(self):
        pattern = r"(?m)^      - name: Apply the SQL files in backend/db\n        run: (.*)$"
        self.assertEqual(self.workflow_runs(pattern), [SQL_APPLY])

    def test_dependency_audit_step_runs_the_exact_command(self):
        self.assertEqual(self.workflow_runs(r"(?m)^        run: (.*pip-audit.*)$"), [PIP_AUDIT])


def make_backend_repo(repo, files):
    repo.mkdir(parents=True)
    git = SUPPORT["git"]
    git(repo, "init", "--quiet", "--initial-branch", "work")
    for index, content in enumerate(({BACKEND_FILE: BACKEND_BASE}, files)):
        for name, text in content.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8", newline="\n")
        git(repo, "add", "--all")
        git(repo, "commit", "--quiet", "--message", "Change files")
        if not index:
            git(repo, "update-ref", "refs/remotes/origin/develop", "HEAD")
    return repo


class BackendCodeEvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name).resolve()
        head = {BACKEND_FILE: BACKEND_HEAD}
        tested = head | {"backend/tests/test_user_store.py": BACKEND_TEST}
        run_check = SUPPORT["run_check"]
        cls.tested = run_check(make_backend_repo(folder / "tested", tested), "--limit", "100")
        cls.untested = run_check(make_backend_repo(folder / "untested", head), "--limit", "100")

    def assert_backend_result(self, report, expected):
        sections = COVERAGE_REPORT(report)
        found = [name for name, lines in sections.items() if any(COVERAGE_LINE in x for x in lines)]
        self.assertEqual(found, expected, report)

    def test_a_backend_change_that_a_test_notices_is_reported_as_noticed(self):
        self.assert_backend_result(self.tested, ["noticed"])

    def test_a_backend_change_with_no_test_is_reported_as_no_test_selected(self):
        self.assert_backend_result(self.untested, ["no test selected"])


if __name__ == "__main__":
    unittest.main()
