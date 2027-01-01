import runpy
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quality-gate"
SUPPORT = runpy.run_path(str(FIXTURES.parent / "windows-test-support.py"))
fixture = runpy.run_path(str(FIXTURES / "quality-gate-test-case.py"))
QualityGateTestCase: Any = fixture["QualityGateTestCase"]
CLEAN, SAMPLE = fixture["CLEAN"], fixture["SAMPLE"]
CHECKS = ("line-limit", "names", "comments", "test-isolation", "symlinks")
FAIL = "FAIL (exit 1)"
HARNESS = "scripts/harness"
TEST_FILE = f"{HARNESS}/test_sample.py"


class QualityChecksTest(QualityGateTestCase):
    def assert_fails(self, check, name, line, text, *args):
        output = self.assert_gate(1, dict.fromkeys(CHECKS, "pass") | {check: FAIL}, *args)
        self.assertIn(f"{name}:{line}: {check}: {text}", output)

    def assert_passes(self):
        self.assert_gate(0, dict.fromkeys(CHECKS, "pass"))

    def test_line_limit_is_199_lines_and_exempts_fixtures(self):
        self.commit({SAMPLE: CLEAN * 199, f"{HARNESS}/fixtures/long-page.py": CLEAN * 300})
        self.assert_passes()
        for content in (CLEAN * 200, CLEAN * 199 + CLEAN.strip()):
            with self.subTest(end=content[-1]):
                self.commit({SAMPLE: content})
                self.assert_fails("line-limit", SAMPLE, 200, "file has 200 lines")

    def test_names_are_kebab_case_and_test_files_are_discoverable(self):
        self.commit({f"{HARNESS}/read-page2.py": CLEAN, TEST_FILE: CLEAN})
        self.assert_passes()
        for name, text in {
            "read_page.py": "use kebab-case",
            "ReadPage.py": "use kebab-case",
            "fixtures/saved_page.py": "use kebab-case",
            "test-page.py": "name test files test_*.py",
            "page_test.py": "name test files test_*.py",
        }.items():
            with self.subTest(name=name):
                path = self.repo / HARNESS / name
                self.commit({f"{HARNESS}/{name}": CLEAN})
                self.assert_fails("names", f"{HARNESS}/{name}", 1, text)
                path.unlink()

    def name_problems(self, name):
        quality_checks = runpy.run_path(str(Path(__file__).resolve().parent / "quality-checks.py"))
        return [text for _, _, text in quality_checks["find_problems"]("names", name)]

    def test_backend_python_names_are_snake_case(self):
        self.assertEqual(self.name_problems("backend/user_store.py"), [])

    def test_backend_hyphenated_python_names_fail_with_snake_case(self):
        self.assertEqual(self.name_problems("backend/user-store.py"), ["use snake_case"])

    def test_scripts_names_stay_kebab_case(self):
        self.assertEqual(self.name_problems("scripts/user_store.py"), ["use kebab-case"])
        self.assertEqual(self.name_problems("backend/tests/test_user_store.py"), [])

    def test_only_tool_directives_are_allowed_as_comments(self):
        directives = "count = 1  # nosec B603, B607\npage = []  # type: ignore[x]\n"
        strings = 'text = "# note"\nimport os  # noqa: F401\n'
        self.commit({SAMPLE: "#!/usr/bin/env python3\n" + directives + strings})
        self.assert_passes()
        for content, line in {
            "count = 1\n# note\n": 2,
            "count = 1  # note\n": 1,
            "count = 1\n#!/usr/bin/env python3\n": 2,
            "count = 1  # nosecret\n": 1,
            "count = 1  # typed: yes\n": 1,
        }.items():
            with self.subTest(content=content):
                self.commit({SAMPLE: content})
                self.assert_fails("comments", SAMPLE, line, "remove the comment")

    def test_tests_that_start_external_tools_fail(self):
        allowed = 'run(["git", "init"])\nrun([sys.executable, "-V"])\nrun(command)\nprint(["uv"])\n'
        start = "import subprocess\nimport sys\nfrom subprocess import run\n"
        self.commit({TEST_FILE: start + allowed, SAMPLE: start + 'run(["uv", "--version"])\n'})
        self.assert_passes()
        for call, tool in {
            'subprocess.run(["uv", "run"])': "uv",
            'subprocess.check_output(("gh", "pr"))': "gh",
            'subprocess.Popen(args=["orca", *sys.argv])': "orca",
            'run("bandit -q", shell=True)': "bandit",
            'run(["ruff"] + sys.argv)': "ruff",
            'run(["mypy"])': "mypy",
            'run(["pip-audit"])': "pip-audit",
            'run(["/opt/bin/detect-secrets-hook"])': "detect-secrets-hook",
        }.items():
            with self.subTest(call=call):
                self.commit({TEST_FILE: f"{start}{call}\n"})
                self.assert_fails("test-isolation", TEST_FILE, 4, f"test starts {tool}")
        self.commit({TEST_FILE: 'import subprocess as sp\n\nsp.call(["uv"])\n'})
        self.assert_fails("test-isolation", TEST_FILE, 3, "test starts uv")

    def test_tests_that_import_network_modules_fail(self):
        safe = "import urllib.parse\nfrom http import HTTPStatus\nfrom . import socket\n"
        self.commit({TEST_FILE: safe, SAMPLE: "import socket\n"})
        self.assert_passes()
        for statement, module in {
            "import socket": "socket",
            "import json, ssl as tls": "ssl",
            "from requests.adapters import HTTPAdapter": "requests",
            "import urllib.request": "urllib.request",
            "from urllib import request": "urllib.request",
            "from urllib.request import urlopen": "urllib.request",
            "from http import client": "http.client",
            "def test():\n    import http.client": "http.client",
        }.items():
            with self.subTest(statement=statement):
                self.commit({TEST_FILE: f"{statement}\n"})
                line = len(statement.splitlines())
                self.assert_fails("test-isolation", TEST_FILE, line, f"test imports {module}")

    def test_symlinks_in_checked_folders_fail_in_both_modes(self):
        SUPPORT["symlink_or_skip"](self.repo / "linked.md", "pyproject.toml")
        self.commit({})
        self.assert_passes()
        for name in (
            "scripts/link.py",
            ".agents/skills",
            ".claude/settings.json",
            "backend/link.py",
        ):
            with self.subTest(name=name):
                link = self.repo / name
                link.parent.mkdir(parents=True, exist_ok=True)
                SUPPORT["symlink_or_skip"](link, "missing-target")
                self.git("add", name)
                self.assertIn(
                    f"{name}:1: symlinks: ", self.assert_gate(1, {"symlinks": FAIL}, "--quick")
                )
                self.assert_passes()
                self.git("commit", "-q", "-m", "[chore] Add link")
                self.assert_fails("symlinks", name, 1, "replace the symlink with a regular file")
                link.unlink()
                self.commit({})

    def test_symlinked_harness_file_is_reported_once_without_reading_its_target(self):
        SUPPORT["symlink_or_skip"](self.repo / HARNESS / "linked.py", "missing.py")
        self.commit({})
        self.assert_fails("symlinks", f"{HARNESS}/linked.py", 1, "replace the symlink")

    def test_full_mode_checks_unchanged_files_and_quick_mode_only_staged_ones(self):
        self.commit({f"{HARNESS}/read_page.py": CLEAN})
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")
        self.assert_fails("names", f"{HARNESS}/read_page.py", 1, "use kebab-case")
        self.assert_gate(0, dict.fromkeys(CHECKS, "not applicable"), "--quick")
        self.write({SAMPLE: "count = 1  # note\n"})
        self.git("add", SAMPLE)
        self.write({SAMPLE: CLEAN})
        self.assert_fails("comments", SAMPLE, 1, "remove the comment", "--quick")

    def test_files_that_cannot_be_parsed_fail_with_their_line(self):
        self.commit({TEST_FILE: 'count = 1\ntext = """open\n'})
        output = self.assert_gate(1, {"comments": FAIL, "test-isolation": FAIL})
        for check in ("comments", "test-isolation"):
            self.assertIn(f"{TEST_FILE}:2: {check}: cannot parse", output)
