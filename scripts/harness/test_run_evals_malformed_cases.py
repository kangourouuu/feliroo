import contextlib
import importlib.util
import io
import shutil
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "run-evals.py"
EVALS_DIR = HARNESS_DIR.parents[1] / "evals"
FIXTURE_REVIEWER = HARNESS_DIR / "fixtures" / "run-evals-malformed" / "reviewer"
BROKEN_CASE = "pr-2-seeded-force-removal"
LATER_CASES = ("pr-3-clean", "pr-3-seeded-author-reviews-own-work")
BAD_EXPECTED = {
    "invalid json": "{broken",
    "missing key": '{"verdict": "CHANGES NEEDED", "file": "AGENTS.md"}',
    "list at the top level": "[]",
    "string at the top level": '"PASS"',
    "null at the top level": "null",
    "string line": '{"verdict": "CHANGES NEEDED", "file": "AGENTS.md", "line": "58"}',
    "bool line": '{"verdict": "CHANGES NEEDED", "file": "AGENTS.md", "line": true}',
    "empty findings": '{"verdict": "CHANGES NEEDED", "findings": []}',
    "non-list findings": '{"verdict": "CHANGES NEEDED", "findings": "AGENTS.md:58"}',
    "non-object finding": '{"verdict": "CHANGES NEEDED", "findings": ["AGENTS.md:58"]}',
    "finding missing file": '{"verdict": "CHANGES NEEDED", "findings": [{"line": 58}]}',
    "finding missing line": '{"verdict": "CHANGES NEEDED", "findings": [{"file": "AGENTS.md"}]}',
    "finding string line": (
        '{"verdict": "CHANGES NEEDED", "findings": [{"file": "AGENTS.md", "line": "58"}]}'
    ),
    "finding bool line": (
        '{"verdict": "CHANGES NEEDED", "findings": [{"file": "AGENTS.md", "line": true}]}'
    ),
    "finding zero line": (
        '{"verdict": "CHANGES NEEDED", "findings": [{"file": "AGENTS.md", "line": 0}]}'
    ),
    "finding empty file": ('{"verdict": "CHANGES NEEDED", "findings": [{"file": "", "line": 58}]}'),
    "both findings and file": (
        '{"verdict": "CHANGES NEEDED", "file": "AGENTS.md", "line": 58,'
        ' "findings": [{"file": "AGENTS.md", "line": 58}]}'
    ),
    "unknown verdict": '{"verdict": "MAYBE"}',
}


def load_module():
    spec = importlib.util.spec_from_file_location("run_evals", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MalformedCaseTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "evals"
        shutil.copytree(FIXTURE_REVIEWER, self.root / "reviewer")
        shutil.copytree(EVALS_DIR / "handoff", self.root / "handoff")
        shutil.copytree(EVALS_DIR / "gates", self.root / "gates")

    def run_main(self) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = self.mod.main([], root=self.root)
        return code, output.getvalue()

    def test_a_bad_expected_file_fails_its_case_and_the_run_continues(self):
        path = self.root / "reviewer" / BROKEN_CASE / "expected.json"
        for name, text in BAD_EXPECTED.items():
            with self.subTest(expected=name):
                path.write_text(text, encoding="utf-8")
                code, output = self.run_main()
                self.assertEqual(code, 1, output)
                self.assertIn(f"FAIL {BROKEN_CASE}: cannot run the case:", output)
                for later in LATER_CASES:
                    self.assertIn(f"PASS {later}", output)
                self.assertIn("3 of 4 cases passed", output)

    def test_a_bad_expected_file_on_a_clean_case_fails_it(self):
        path = self.root / "reviewer" / "pr-2-clean" / "expected.json"
        for name, text in BAD_EXPECTED.items():
            with self.subTest(expected=name):
                path.write_text(text, encoding="utf-8")
                code, output = self.run_main()
                self.assertEqual(code, 1, output)
                self.assertIn("FAIL pr-2-clean: cannot run the case:", output)
                self.assertIn("3 of 4 cases passed", output)


if __name__ == "__main__":
    unittest.main()
