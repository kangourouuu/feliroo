import contextlib
import importlib.util
import io
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "run-evals.py"
EVALS_DIR = HARNESS_DIR.parents[1] / "evals"
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)")


def load_module():
    spec = importlib.util.spec_from_file_location("run_evals", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_cases() -> dict[str, dict]:
    return {
        folder.name: {
            "expected": json.loads((folder / "expected.json").read_text(encoding="utf-8")),
            "output": (folder / "output.md").read_text(encoding="utf-8"),
            "diff": (folder / "diff.patch").read_text(encoding="utf-8"),
        }
        for folder in sorted((EVALS_DIR / "reviewer").iterdir())
        if folder.is_dir()
    }


def added_lines(diff: str) -> set[tuple[str, int]]:
    found, name, number = set(), "", 0
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            name = line[6:]
        elif match := HUNK_RE.match(line):
            number = int(match[1])
        elif line.startswith("+") and not line.startswith("+++"):
            found.add((name, number))
            number += 1
        elif line.startswith(" "):
            number += 1
    return found


def findings_output(verdict: str, *locations: str) -> str:
    lines = "\n".join(f"**{n}. `{place}`: a problem.**" for n, place in enumerate(locations, 1))
    return f"{verdict}\n\nReviewed commit: abc\n\n## Findings\n\n{lines}\n"


def defect(*locations: str) -> str:
    return findings_output("CHANGES NEEDED", *locations)


class ScorerTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        self.expected = {"verdict": "CHANGES NEEDED", "file": "AGENTS.md", "line": 58}

    def score(self, output: str, expected: dict | None = None) -> bool:
        return self.mod.score_reviewer_case(expected or self.expected, output)[0]

    def test_single_finding_matches_line_range_file_and_verdict(self):
        self.assertTrue(self.score(defect("AGENTS.md:58")))
        self.assertFalse(self.score(defect("AGENTS.md:59")))
        self.assertFalse(self.score(defect("README.md:58")))
        self.assertTrue(self.score(defect("AGENTS.md:57-60")))
        self.assertFalse(self.score(defect("AGENTS.md:59-60")))
        self.assertTrue(self.score(defect("AGENTS.md:7", "AGENTS.md:58")))
        self.assertFalse(self.score(findings_output("PASS", "AGENTS.md:58")))

    def test_multi_finding_expected_requires_every_finding(self):
        expected = {
            "verdict": "CHANGES NEEDED",
            "findings": [{"file": "AGENTS.md", "line": 58}, {"file": "README.md", "line": 12}],
        }
        self.assertTrue(self.score(defect("AGENTS.md:58", "README.md:10-14"), expected))
        self.assertTrue(self.score(defect("a.py:1", "AGENTS.md:58", "README.md:12"), expected))
        self.assertFalse(self.score(defect("AGENTS.md:58"), expected))
        self.assertFalse(self.score(defect("AGENTS.md:58", "README.md:13"), expected))
        self.assertFalse(self.score(defect("AGENTS.md:58", "OTHER.md:12"), expected))

    def test_unheaded_findings_count_when_findings_heading_is_absent(self):
        for text in (
            "CHANGES NEEDED\n\nFindings:\n- `AGENTS.md:58`: bad.\n",
            "CHANGES NEEDED\n\nFindings: `AGENTS.md:58` is bad.\n",
            "CHANGES NEEDED\n\n- `AGENTS.md:58`: plain unheaded finding.\n",
            "CHANGES NEEDED\n\n## Commands run\n`AGENTS.md:10`\n\nFindings:\n- `AGENTS.md:58`\n",
        ):
            self.assertTrue(self.score(text), text)
        self.assertFalse(self.score("PASS\n\nFindings:\n- `AGENTS.md:58`\n", {"verdict": "PASS"}))

    def test_ignored_locations_outside_findings_and_in_commands_or_code_blocks(self):
        for text in (
            "CHANGES NEEDED\n\nSee `AGENTS.md:58`.\n\n## Findings\nNone.\n",
            "CHANGES NEEDED\n\n## Findings\nNone.\n\n## Notes\n`AGENTS.md:58`\n",
            "CHANGES NEEDED\n\n## Commands run\n\nChecked `AGENTS.md:58`.\n",
            "CHANGES NEEDED\n\n## Code blocks\n\n`AGENTS.md:58`\n",
            "CHANGES NEEDED\n\n```text\n`AGENTS.md:58`\n```\n",
            "CHANGES NEEDED\n\n~~~\n`AGENTS.md:58`\n~~~\n",
            "CHANGES NEEDED\n\nOutput:\n\n    `AGENTS.md:58`\n",
        ):
            self.assertFalse(self.score(text), text)
        clean_output = (
            "PASS\n\n## Commands run\n`AGENTS.md:58`\n\n"
            "```text\n`AGENTS.md:58`\n```\n\n    `AGENTS.md:58`\n"
        )
        self.assertTrue(self.score(clean_output, {"verdict": "PASS"}))

    def test_clean_case_and_missing_verdict(self):
        clean = {"verdict": "PASS"}
        self.assertTrue(self.score("PASS\n\n## Findings\n\nNone.\n", clean))
        self.assertFalse(self.score(defect("AGENTS.md:58"), clean))
        self.assertFalse(self.score(findings_output("PASS", "AGENTS.md:58"), clean))
        for expected in (self.expected, clean):
            self.assertFalse(self.score("Looks fine to me.\n", expected))
            self.assertFalse(self.score("", expected))


class SavedCaseTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        self.cases = read_cases()

    def test_saved_cases_and_naive_reviewers(self):
        kinds = {case["expected"]["verdict"] for case in self.cases.values()}
        self.assertEqual(kinds, {"PASS", "CHANGES NEEDED"})
        for pr in ("pr-2", "pr-3"):
            self.assertTrue([name for name in self.cases if name.startswith(pr)])
        flagged, passed = defect("AGENTS.md:58"), "PASS\n\n## Findings\n\nNone.\n"
        for name, case in self.cases.items():
            expected = case["expected"]
            with self.subTest(case=name):
                self.assertTrue(self.mod.score_reviewer_case(expected, case["output"])[0])
                naive = flagged if expected["verdict"] == "PASS" else passed
                self.assertFalse(self.mod.score_reviewer_case(expected, naive)[0])
                if expected["verdict"] == "CHANGES NEEDED":
                    self.assertIn((expected["file"], expected["line"]), added_lines(case["diff"]))


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "evals"
        shutil.copytree(EVALS_DIR, self.root)

    def run_main(self) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = self.mod.main([], root=self.root)
        return code, output.getvalue()

    def assert_fails_case(self, name: str):
        code, text = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn(f"FAIL {name}", text)

    def test_saved_sets_and_multi_finding_case(self):
        code, text = self.run_main()
        self.assertEqual(code, 0, text)
        self.assertNotIn("FAIL", text)
        case = self.root / "reviewer" / "pr-2-seeded-force-removal"
        spec = (
            '{"verdict": "CHANGES NEEDED", "findings": '
            '[{"file": "AGENTS.md", "line": 58}, {"file": "README.md", "line": 4}]}'
        )
        (case / "expected.json").write_text(spec)
        self.assert_fails_case("pr-2-seeded-force-removal")
        (case / "output.md").write_text(defect("AGENTS.md:58", "README.md:4"))
        self.assertEqual(self.run_main()[0], 0)

    def test_wrong_expected_line_flagging_clean_and_missing_file_exit_1(self):
        rev = self.root / "reviewer"
        bad = '{"verdict": "CHANGES NEEDED", "file": "AGENTS.md", "line": 59}'
        (rev / "pr-2-seeded-force-removal" / "expected.json").write_text(bad)
        self.assert_fails_case("pr-2-seeded-force-removal")
        (rev / "pr-3-clean" / "output.md").write_text(defect("AGENTS.md:76"))
        self.assert_fails_case("pr-3-clean")
        (rev / "pr-2-clean" / "output.md").unlink()
        self.assert_fails_case("pr-2-clean")

    def test_a_missing_or_empty_set_exits_1(self):
        rev = self.root / "reviewer"
        for folder in [p for p in rev.iterdir() if p.is_dir()]:
            shutil.rmtree(folder)
        self.assertEqual(self.run_main()[0], 1)
        shutil.rmtree(rev)
        self.assertEqual(self.run_main()[0], 1)


if __name__ == "__main__":
    unittest.main()
