import runpy
from pathlib import Path
from typing import Any
from unittest import mock

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quality-gate"
fixture = runpy.run_path(str(FIXTURES / "quality-gate-test-case.py"))
QualityGateTestCase: Any = fixture["QualityGateTestCase"]
CLEAN, RECORDED = fixture["CLEAN"], fixture["RECORDED"]
FOLDERS = ("scripts/other", "scripts")
CHECKS = (
    "lint",
    "format",
    "types",
    "build",
    "security",
    "line-limit",
    "names",
    "comments",
    "test-isolation",
    "secrets",
)
SHELL_CALL = {
    "source": 'import subprocess\n\nsubprocess.run("ls", shell=True)\n',
    "output": ">> Issue: [B602:subprocess_popen_with_shell_equals_true] subprocess call with "
    "shell=True seems safe, but may be changed in the future, consider rewriting without shell\n"
    "   Severity: Low   Confidence: High\n   Location: scripts/harness/sample.py:3:0\n",
}


class ScriptsFolderTest(QualityGateTestCase):
    def assert_fails_in_both_folders(self, check, name, content, text, others=CHECKS):
        for folder in FOLDERS:
            with self.subTest(folder=folder):
                path = self.repo / folder / name
                self.commit({f"{folder}/{name}": content})
                result = {check: "FAIL (exit 1)"}
                self.assertIn(
                    text, self.assert_gate(1, result | dict.fromkeys(others, "pass") | result)
                )
                path.unlink()

    def test_clean_file_passes_every_check_in_both_folders(self):
        for folder in FOLDERS:
            with self.subTest(folder=folder):
                self.commit({f"{folder}/sample.py": CLEAN})
                self.assert_gate(0, dict.fromkeys(CHECKS, "pass"))
                (self.repo / folder / "sample.py").unlink()

    def test_type_error_fails(self):
        source = RECORDED["types"]["source"]
        self.assert_fails_in_both_folders("types", "sample.py", source, "[assignment]")

    def test_syntax_error_fails(self):
        self.assert_fails_in_both_folders(
            "build", "sample.py", "def broken(:\n", "SyntaxError", others=()
        )

    def test_shell_call_fails(self):
        with mock.patch.dict(RECORDED, security=SHELL_CALL):
            self.assert_fails_in_both_folders("security", "sample.py", SHELL_CALL["source"], "B602")

    def test_file_of_200_lines_fails(self):
        self.assert_fails_in_both_folders(
            "line-limit", "sample.py", CLEAN * 200, "sample.py:200: line-limit: file has 200 lines"
        )

    def test_name_that_is_not_kebab_case_fails(self):
        self.assert_fails_in_both_folders(
            "names", "read_page.py", CLEAN, "read_page.py:1: names: use kebab-case"
        )

    def test_comment_fails(self):
        self.assert_fails_in_both_folders(
            "comments", "sample.py", "count = 1  # note\n", "sample.py:1: comments: remove"
        )

    def test_network_import_in_a_test_fails(self):
        self.assert_fails_in_both_folders(
            "test-isolation", "test_sample.py", "import socket\n", "test imports socket"
        )
