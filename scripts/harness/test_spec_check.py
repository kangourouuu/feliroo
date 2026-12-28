import runpy
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

SUPPORT = runpy.run_path(str(Path(__file__).resolve().parent / "spec-check-test-support.py"))
SCRIPT_PATH = SUPPORT["SCRIPT_PATH"]
VALID_SPEC = SUPPORT["VALID_SPEC"]
VALID_REPORT = SUPPORT["VALID_REPORT"]


class SpecCheckTests(unittest.TestCase):
    write_temp_file = SUPPORT["write_temp_file"]
    run_check = SUPPORT["run_check"]
    check_content = SUPPORT["check_content"]

    def test_complete_spec_passes(self):
        code, stdout, _ = self.check_content(VALID_SPEC, "spec")
        self.assertEqual((code, stdout), (0, ""))

    def test_missing_each_spec_section_fails_and_names_it(self):
        headings = [
            "## Target",
            "## Change",
            "## Allowed files",
            "## Constraints",
            "## Evidence",
            "## Business rule",
        ]
        for heading in headings:
            with self.subTest(heading=heading):
                code, stdout, _ = self.check_content(
                    VALID_SPEC.replace(heading, "## Unrelated"), "spec"
                )
                self.assertEqual(code, 1)
                self.assertIn(heading, stdout)

    def test_empty_spec_section_fails(self):
        code, stdout, _ = self.check_content(
            VALID_SPEC.replace("Add spec-check.py and unit tests.", "   "), "spec"
        )
        self.assertEqual(code, 1)
        self.assertIn("## Change", stdout)

    def test_spec_business_rule_values(self):
        valid = [
            "yes",
            "no",
            "Yes.",
            "No - tooling only",
            "- yes",
            "**no**",
            "**Yes**",
            "**No** - tooling only",
            "__No__ - docs",
            "`no` - docs",
            "yes, customer-facing",
        ]
        for value in valid:
            with self.subTest(valid=value):
                code, stdout, _ = self.check_content(
                    VALID_SPEC.replace("\nno\n", f"\n{value}\n"), "spec"
                )
                self.assertEqual(code, 0, stdout)
        for value in ["maybe", "**maybe**", "yes/no", "yes or no", "none", "TBD"]:
            with self.subTest(invalid=value):
                code, stdout, _ = self.check_content(
                    VALID_SPEC.replace("\nno\n", f"\n{value}\n"), "spec"
                )
                self.assertEqual(code, 1)
                self.assertIn("## Business rule", stdout)

    def test_spec_status_line_required_and_exact(self):
        bad_lines = [
            "",
            "**status:** READY",
            "**STATUS:** READY",
            "**Status:** ready",
            "**Status:** DONE",
            "**Status:**",
        ]
        cases = [VALID_SPEC.replace("**Status:** READY", line) for line in bad_lines] + [
            VALID_SPEC + "\n**Status:** READY\n"
        ]
        for content in cases:
            with self.subTest(content=content):
                code, stdout, _ = self.check_content(content, "spec")
                self.assertEqual(code, 1)
                self.assertTrue(stdout.strip())

    def test_fenced_heading_does_not_satisfy_missing_section(self):
        fences = [
            "```markdown\n## Evidence\nInside\n```",
            "``` text\n## Evidence\nInside\n```",
            "~~~ text\n## Evidence\nInside\n~~~",
            "- ```markdown\n## Evidence\nInside\n```",
            "- Example:\n\n    ```markdown\n    ## Evidence\n    Inside\n    ````",
        ]
        for fence in fences:
            with self.subTest(fence=fence):
                content = VALID_SPEC.replace("## Evidence\nUnit tests pass.", "") + f"\n{fence}\n"
                code, stdout, _ = self.check_content(content, "spec")
                self.assertEqual(code, 1)
                self.assertIn("## Evidence", stdout)

    def test_missing_or_unreadable_file_exits_two(self):
        code, _, stderr = self.run_check(["/nonexistent/path/spec.md", "--kind", "spec"])
        self.assertEqual(code, 2)
        self.assertIn("missing file", stderr)
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        code, _, stderr = self.run_check([temp_dir.name, "--kind", "spec"])
        self.assertEqual(code, 2)
        self.assertIn("unreadable file", stderr)

    def test_usage_errors_exit_two(self):
        path = self.write_temp_file(VALID_SPEC)
        for argv in [
            [],
            [str(path)],
            [str(path), "--kind", "other"],
            [str(path), "--kind", "spec", "--bad"],
        ]:
            with self.subTest(argv=argv):
                code, _, _ = self.run_check(argv)
                self.assertEqual(code, 2)

    def test_cli_entrypoint_exit_codes(self):
        valid_path = self.write_temp_file(VALID_REPORT)
        invalid_path = self.write_temp_file("## Handoff\n")
        ok = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(valid_path), "--kind", "report"],
            check=False,
            capture_output=True,
            text=True,
        )  # nosec B603
        bad = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), str(invalid_path), "--kind", "report"],
            check=False,
            capture_output=True,
            text=True,
        )  # nosec B603
        usage = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--kind", "bad"],
            check=False,
            capture_output=True,
            text=True,
        )  # nosec B603
        self.assertEqual(ok.returncode, 0)
        self.assertEqual(bad.returncode, 1)
        self.assertGreaterEqual(len(bad.stdout.strip().splitlines()), 4)
        self.assertEqual(usage.returncode, 2)

    def test_unchanged_template_fails_and_names_placeholders(self):
        skill = Path(__file__).parents[2] / ".agents/skills/write-dispatch-spec"
        template = (skill / "spec-template.md").read_text(encoding="utf-8")
        code, stdout, _ = self.check_content(template, "spec")
        self.assertEqual(code, 1)
        for placeholder in ("<commit-hash>", "<path/to/file>", "<yes or no>"):
            self.assertIn(placeholder, stdout)

    def test_placeholder_outside_fence_fails_and_fenced_passes(self):
        for line in ("``<n>`` and <n>", "`<n>` and <n>", "`<n>`", "``<n>``", "```<n>```"):
            content = VALID_SPEC.replace("Standard library only.", line)
            self.assertEqual(self.check_content(content, "spec")[0], 1)
        quoted = VALID_SPEC.replace("Standard library only.", "Quote `<n>` in the report.")
        self.assertEqual(self.check_content(quoted, "spec")[0], 1)
        fenced = VALID_SPEC.replace("Standard library only.", "```\n<n>\n```")
        self.assertEqual(self.check_content(fenced, "spec")[:2], (0, ""))

    def test_tbd_with_reason_only_under_base_commit_and_branch(self):
        target = "Validate spec and report files."
        ok = VALID_SPEC.replace(target, "- Base commit: TBD: later\n- Branch: TBD: now")
        self.assertEqual(self.check_content(ok, "spec")[:2], (0, ""))
        span = VALID_SPEC.replace("scripts/harness/spec-check.py", "`TBD: <reason>` here")
        self.assertEqual(self.check_content(span, "spec")[0], 1)
        for old, new in [
            ("- scripts/harness/spec-check.py", "Allowed files: TBD: decided after review"),
            (target, "- Goal: TBD: outcome after review"),
            (target, "- Goal: tbd: later"),
            (target, "- Base commit: TBD:"),
            (target, "- Base commit: tbd: later"),
            (target, "- Branch: TBD:"),
        ]:
            code = self.check_content(VALID_SPEC.replace(old, new), "spec")[0]
            self.assertEqual(code, 1, new)

    def test_business_rule_without_yes_or_no_fails(self):
        for value in ("", "<yes or no>"):
            content = VALID_SPEC.replace("\nno\n", f"\n{value}\n")
            code, stdout, _ = self.check_content(content, "spec")
            self.assertEqual(code, 1)
            self.assertIn("## Business rule", stdout)


if __name__ == "__main__":
    unittest.main()
