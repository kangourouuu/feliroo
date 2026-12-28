import runpy
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "spec-check-test-support.py"))
VALID_SPEC = SUPPORT["VALID_SPEC"]
VALID_REPORT = SUPPORT["VALID_REPORT"]


class SpecCheckTests(unittest.TestCase):
    write_temp_file = SUPPORT["write_temp_file"]
    run_check = SUPPORT["run_check"]
    check_content = SUPPORT["check_content"]

    def test_fenced_block_counts_as_section_content(self):
        spec = VALID_SPEC.replace(
            "- scripts/harness/spec-check.py", "```\nscripts/harness/spec-check.py\n````"
        )
        code, stdout, _ = self.check_content(spec, "spec")
        self.assertEqual(code, 0, stdout)
        blocks = [
            "```text\nRan tests\n```",
            "``` text\na.py\n```",
            "~~~ text\na.py\n~~~~",
            "1. Edited:\n\n    ```bash\n    # run tests\n    ls\n    ```",
            "- ```text\na.py\n```",
        ]
        for block in blocks:
            with self.subTest(block=block):
                code, stdout, _ = self.check_content(
                    VALID_REPORT.replace("- scripts/harness/spec-check.py", block), "report"
                )
                self.assertEqual(code, 0, stdout)

    def test_inline_triple_backticks_do_not_hide_following_sections(self):
        for inline in ["```a.py```", "See ```code``` in prose", "- See ```code``` in prose"]:
            with self.subTest(inline=inline):
                code, stdout, _ = self.check_content(
                    VALID_REPORT.replace("- scripts/harness/spec-check.py", inline), "report"
                )
                self.assertEqual(code, 0, stdout)

    def test_complete_report_accepts_all_allowed_statuses(self):
        for status in ["DONE", "DONE_WITH_CONCERNS", "BLOCKED", "NEEDS_CONTEXT", "WAITING"]:
            with self.subTest(status=status):
                code, stdout, _ = self.check_content(
                    VALID_REPORT.replace("**Status:** DONE", f"**Status:** {status}"), "report"
                )
                self.assertEqual((code, stdout), (0, ""))

    def test_report_bad_missing_or_duplicate_status_fails(self):
        bad_lines = ["**Status:** IN_PROGRESS", "**Status:** done", "**Status:**", ""]
        cases = [VALID_REPORT.replace("**Status:** DONE", line) for line in bad_lines] + [
            VALID_REPORT + "\n**Status:** WAITING\n"
        ]
        for content in cases:
            with self.subTest(content=content):
                code, stdout, _ = self.check_content(content, "report")
                self.assertEqual(code, 1)
                self.assertTrue(stdout.strip())

    def test_report_missing_handoff_or_subsection_fails(self):
        for heading in ["## Handoff", "### Changed files", "### Open items", "### Evidence"]:
            with self.subTest(heading=heading):
                replacement = "## Other" if heading.startswith("## ") else "### Other"
                code, stdout, _ = self.check_content(
                    VALID_REPORT.replace(heading, replacement), "report"
                )
                self.assertEqual(code, 1)
                self.assertIn(heading, stdout)

    def test_report_empty_subsection_and_status_only_subsection_fail(self):
        code, stdout, _ = self.check_content(VALID_REPORT.replace("None.", "   "), "report")
        self.assertEqual(code, 1)
        self.assertIn("### Open items", stdout)
        status_only = "## Handoff\n\n### Changed files\n- a.py\n\n### Open items\nNone.\n\n### Evidence\n\n**Status:** DONE\n"
        code, stdout, _ = self.check_content(status_only, "report")
        self.assertEqual(code, 1)
        self.assertIn("### Evidence", stdout)

    def test_report_subsections_outside_handoff_fail(self):
        content = "## Notes\n\n### Changed files\n- a.py\n\n### Open items\nNone.\n\n### Evidence\nOK.\n\n## Handoff\n\n**Status:** DONE\n"
        code, stdout, _ = self.check_content(content, "report")
        self.assertEqual(code, 1)
        self.assertIn("### Changed files", stdout)

    def test_report_that_names_no_dispatch_fails(self):
        variants = [
            VALID_REPORT.replace("**Dispatch:** ctx_1\n\n", ""),
            VALID_REPORT.replace("**Dispatch:** ctx_1", "**Dispatch:** <id>"),
            VALID_REPORT.replace("**Dispatch:** ctx_1", "```text\n**Dispatch:** ctx_1\n```"),
        ]
        for content in variants:
            with self.subTest(content=content):
                code, stdout, _ = self.check_content(content, "report")
                self.assertEqual(code, 1)
                self.assertIn("missing dispatch: **Dispatch:**", stdout)

    def test_dispatch_line_must_hold_only_an_id_with_at_most_three_leading_spaces(self):
        cases = {
            "text after the id": VALID_REPORT.replace(
                "**Dispatch:** ctx_1", "**Dispatch:** ctx_1 follow-up"
            ),
            "four leading spaces": VALID_REPORT.replace(
                "**Dispatch:** ctx_1", "    **Dispatch:** ctx_1"
            ),
        }
        for label, content in cases.items():
            with self.subTest(label=label):
                code, stdout, _ = self.check_content(content, "report")
                self.assertEqual(code, 1)
                self.assertIn("missing dispatch: **Dispatch:**", stdout)
        indented = VALID_REPORT.replace("**Dispatch:** ctx_1", "   **Dispatch:** ctx_1")
        self.assertEqual(self.check_content(indented, "report")[:2], (0, ""))


if __name__ == "__main__":
    unittest.main()
