import json
import runpy
import tempfile
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
ROOT = HARNESS.parents[1]
FIXTURES = json.loads((HARNESS / "fixtures/score-pr-review/cases.json").read_text())
CHECKS = runpy.run_path(str(HARNESS / "review-checks.py"))
SCORER = runpy.run_path(str(HARNESS / "score-pr-review.py"))
OID = "a" * 40


def body(verdict, findings):
    code = 0 if verdict == "PASS" else 1
    return f"{verdict}\nReviewed commit {OID}\n`quality-gate.py`: exit {code}\n{findings}"


def score(verdict, findings, diff=None, root=ROOT):
    comment = {"authorAssociation": "OWNER", "createdAt": "1", "body": body(verdict, findings)}
    return SCORER["score_review"](diff or FIXTURES["diff"], {"comments": [comment]}, OID, root)


class ReviewGroupingTests(unittest.TestCase):
    def test_command_heading_location_is_grounded(self):
        findings = "## Findings\n### 1. Command parsing skips flag `src/app.py:2`\n"
        self.assertTrue(score("CHANGES NEEDED", findings)["passed"])

    def test_command_heading_location_rejects_pass(self):
        findings = "## Findings\n### 1. Command nit `src/app.py:2`\n"
        self.assertFalse(score("PASS", findings)["passed"])

    def test_unheaded_change_finding_heading_is_scanned(self):
        changes = "### Commands\npython run-evals.py\n### Findings\n#### 1. `src/app.py:2` — Bug\n"
        self.assertTrue(score("CHANGES NEEDED", changes)["passed"])

    def test_unheaded_pass_finding_heading_is_a_citation(self):
        passed = "### Findings\n#### 1. `src/app.py:2` — Nit\n"
        self.assertFalse(score("PASS", passed)["passed"])

    def test_findings_heading_without_parent_keeps_saved_items_separate(self):
        findings = "### Commands run\n- pytest\n### Findings\n1. `src/app.py:2`\n2. `README.md:1`\n"
        with tempfile.TemporaryDirectory() as temp:
            saved = SCORER["save_case"](
                Path(temp) / "case",
                FIXTURES["two_files"],
                body("CHANGES NEEDED", findings),
                OID,
                None,
                Path(temp),
            )
            expected = json.loads((Path(temp) / "case" / "expected.json").read_text())
        self.assertTrue(saved["passed"])
        self.assertEqual(expected["findings"], ["src/app.py:2", "README.md:1"])

    def test_findings_heading_without_parent_tracks_each_touched_primary(self):
        findings = "### Findings\n1. `AGENTS.md:1`\n2. `src/app.py:2`\n"
        self.assertTrue(score("CHANGES NEEDED", findings)["passed"])

    def test_findings_label_discards_summary_preamble(self):
        findings = "### Summary\nFindings:\n1. `AGENTS.md:1`\n2. `src/app.py:2`\n"
        self.assertTrue(score("CHANGES NEEDED", findings)["passed"])

    def test_findings_label_before_findings_heading_is_ignored(self):
        changes = (
            "## Summary\nFindings: see `fabricated/file.py:999`\n"
            "## Commands run\n- pytest\n## Findings\n1. `src/app.py:2`\n"
        )
        passed = "## Summary\nFindings: checked `src/app.py:2`\n## Findings\nNone.\n"
        self.assertTrue(score("CHANGES NEEDED", changes)["passed"])
        self.assertTrue(score("PASS", passed)["passed"])

    def test_repeated_findings_label_preserves_earlier_citations(self):
        findings = "### Summary\nFindings: `src/app.py:2`\nFindings: None\n"
        self.assertFalse(score("PASS", findings)["passed"])

    def test_findings_heading_stops_at_same_or_higher_heading(self):
        for trailer in ("### Notes\n", "## Notes\n"):
            with self.subTest(trailer=trailer):
                findings = f"### Findings\n1. `src/app.py:2`\n{trailer}- `fabricated/file.py:999`\n"
                self.assertTrue(score("CHANGES NEEDED", findings)["passed"])

    def test_command_finding_heading_inside_findings_is_scanned(self):
        for prefix in ("", "## Commands\npython run-evals.py\n"):
            with self.subTest(prefix=prefix):
                findings = (
                    f"{prefix}### Findings\n#### 1. Command parsing skips flag `src/app.py:2`\n"
                )
                self.assertTrue(score("CHANGES NEEDED", findings)["passed"])

    def test_command_and_code_block_finding_headings_are_pass_citations(self):
        for prefix, title in (
            ("", "Command nit"),
            ("", "Code block nit"),
            ("## Commands\npython run-evals.py\n", "Command nit"),
        ):
            with self.subTest(prefix=prefix, title=title):
                findings = f"{prefix}### Findings\n#### 1. {title} `src/app.py:2`\n"
                findings += "- Detail: `src/app.py:2`\n"
                self.assertFalse(score("PASS", findings)["passed"])

    def test_preamble_location_does_not_merge_with_first_list_item(self):
        lines = CHECKS["finding_lines"](
            "## Findings\nPreamble mentions `AGENTS.md:19`.\n1. `src/app.py:2`\n"
        )
        self.assertEqual(
            CHECKS["finding_locations"](lines),
            [[("AGENTS.md", 19, 19)], [("src/app.py", 2, 2)]],
        )

    def test_heading_bullets_form_one_saved_primary(self):
        findings = (
            "## Findings\n### 1. Rule issue `src/app.py:2`\n"
            "- Detail: `README.md:1`\n- Context: `AGENTS.md:1`\n"
        )
        with tempfile.TemporaryDirectory() as temp:
            saved = SCORER["save_case"](
                Path(temp) / "case", FIXTURES["diff"], body("CHANGES NEEDED", findings), OID, None
            )
            expected = json.loads((Path(temp) / "case" / "expected.json").read_text())
        self.assertTrue(saved["passed"])
        self.assertEqual(expected["findings"], ["src/app.py:2"])

    def test_untouched_heading_primary_does_not_use_context_as_primary(self):
        findings = (
            "## Findings\n### 1. Rule issue `AGENTS.md:1`\n"
            "- Detail: `README.md:1`\n- Context: `src/app.py:2`\n"
        )
        self.assertFalse(score("CHANGES NEEDED", findings)["passed"])

    def test_dotfile_uses_diff_location_without_checkout(self):
        with tempfile.TemporaryDirectory() as temp:
            result = score(
                "CHANGES NEEDED",
                "## Findings\n- `.gitignore:2`\n",
                FIXTURES["diff"] + FIXTURES["dotfiles"],
                Path(temp),
            )
        self.assertTrue(result["passed"])

    def test_blank_context_advances_lines_and_allows_next_file(self):
        files = CHECKS["diff_locations"](FIXTURES["two_files"])
        self.assertEqual(files["src/app.py"], {1, 2, 3, 4})
        self.assertEqual(files["README.md"], {1, 2})
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(
                CHECKS["check_location"](("src/app.py", 4, 4), files, Path(temp)), (True, True)
            )


if __name__ == "__main__":
    unittest.main()
