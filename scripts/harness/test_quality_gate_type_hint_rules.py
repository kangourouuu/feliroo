import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TYPE_HINT_RULES = [
    "ANN001",
    "ANN002",
    "ANN003",
    "ANN201",
    "ANN202",
    "ANN204",
    "ANN205",
    "ANN206",
]
FILES_WITHOUT_TYPE_HINTS = (
    "test_*.py",
    "**/fixtures/**",
    "*-test-support.py",
    "scripts/check-source-rules.py",
    "scripts/check-sources-and-questions.py",
    "scripts/harness/spec-check.py",
    "scripts/harness/spec-placeholder-rules.py",
    "scripts/harness/sync-agent-copies.py",
)


class TypeHintRulesTest(unittest.TestCase):
    def setUp(self):
        config = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.tools = tomllib.loads(config)["tool"]

    def test_ruff_requires_type_hints_except_in_tests_and_five_named_files(self):
        expected = {
            "extend-select": TYPE_HINT_RULES,
            "per-file-ignores": {name: ["ANN"] for name in FILES_WITHOUT_TYPE_HINTS},
        }
        self.assertEqual(self.tools["ruff"].get("lint"), expected)

    def test_mypy_checks_the_scripts_folder_and_skips_only_missing_yaml_stubs(self):
        self.assertEqual(self.tools["mypy"]["files"], ["scripts"])
        modules = ["yaml", "markdownify", "bs4", "pdfplumber"]
        expected = [{"module": modules, "ignore_missing_imports": True}]
        self.assertEqual(self.tools["mypy"].get("overrides"), expected)
