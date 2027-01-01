import runpy
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
CODE_SUFFIXES = (
    ".pyi",
    ".pyw",
    ".ipynb",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".mts",
    ".cts",
    ".vue",
    ".svelte",
    ".sh",
    ".bash",
    ".ps1",
    ".bat",
    ".cmd",
    ".sql",
)


class UncheckedCodeTest(unittest.TestCase):
    def setUp(self):
        module = runpy.run_path(str(HARNESS_DIR / "unchecked-code.py"))
        self.find_unchecked_code = module["find_unchecked_code"]

    def assert_unchecked(self, names):
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(self.find_unchecked_code([name]), [name])

    def assert_ignored(self, names):
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(self.find_unchecked_code([name]), [])

    def test_code_in_other_languages_is_unchecked_in_any_folder_and_case(self):
        for suffix in CODE_SUFFIXES:
            self.assert_unchecked(
                (f"web/file{suffix}", f"scripts/file{suffix}", f"web/FILE{suffix.upper()}", suffix)
            )

    def test_python_outside_the_checked_folders_is_unchecked(self):
        self.assert_unchecked(("main.py", "app/main.py", "web/x.py", "scripts.py", "Scripts/a.py"))

    def test_python_in_the_backend_folder_is_checked(self):
        self.assert_ignored(("backend/main.py", "backend/app/main.py", "backend/scripts/a.py"))

    def test_sql_directly_in_the_backend_db_folder_is_checked(self):
        self.assert_ignored(("backend/db/schema.sql",))

    def test_sql_outside_backend_db_or_in_upper_case_is_unchecked(self):
        self.assert_unchecked(
            ("backend/schema.sql", "backend/db/nested/x.sql", "backend/db/schema.SQL")
        )
        self.assert_unchecked(("scripts/a.sql", "db/a.sql"))

    def test_hidden_and_cache_python_in_the_backend_folder_is_unchecked(self):
        self.assert_unchecked(("backend/.hidden/x.py", "backend/__pycache__/x.py"))

    def test_python_that_the_tools_skip_inside_the_scripts_folder_is_unchecked(self):
        self.assert_unchecked(
            (
                "scripts/loader.PY",
                "scripts/loader.Py",
                "scripts/.hidden/bad.py",
                "scripts/.bad.py",
                "scripts/.py",
                "scripts/site-packages/bad.py",
                "scripts/node_modules/bad.py",
                "scripts/__pycache__/bad.py",
                "scripts/CVS/bad.py",
                "scripts/other/CVS/deep/bad.py",
                "scripts/other/node_modules/deep/bad.py",
            )
        )

    def test_python_that_the_gate_selects_is_not_reported(self):
        self.assert_ignored(
            (
                "scripts/a.py",
                "scripts/other/deep/a.py",
                "scripts/harness/fixtures/a.py",
                "scripts/node_modules.py",
                "scripts/my-site-packages/a.py",
                "scripts/version.2/a.py",
            )
        )

    def test_files_that_are_not_code_are_not_reported(self):
        self.assert_ignored(
            (
                "README.md",
                "data/sources.yaml",
                "data/page.json",
                "data/page.html",
                "evals/diff.patch",
                ".githooks/pre-commit",
                "docs/sql",
                "docs/schema.sql.md",
            )
        )

    def test_every_unchecked_file_is_returned_in_order(self):
        names = ["web/b.ts", "README.md", "scripts/a.py", "backend/main.py", "db/a.sql"]
        self.assertEqual(self.find_unchecked_code(names), ["web/b.ts", "db/a.sql"])


class UncheckedCodeGuardTest(unittest.TestCase):
    def test_the_rule_file_is_a_guarded_harness_script(self):
        protected = runpy.run_path(str(HARNESS_DIR / "protected-paths.py"))
        self.assertIn("unchecked-code.py", protected["GUARDED_HARNESS"])
