import ast
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parent / "hook-command-dirs.py"


class HookCommandDirsImportTest(unittest.TestCase):
    def test_future_annotations_import_is_the_first_statement(self):
        """Python 3.12 evaluates the DirState annotations inside its own class body and raises NameError unless the future import defers them."""
        first = ast.parse(MODULE.read_text(encoding="utf-8")).body[0]
        self.assertIsInstance(first, ast.ImportFrom)
        self.assertEqual(first.module, "__future__")
        self.assertEqual([alias.name for alias in first.names], ["annotations"])
