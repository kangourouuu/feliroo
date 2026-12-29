import json
import runpy
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "merge-gates"
TEMPLATE = HARNESS_DIR.parents[1] / ".github" / "pull_request_template.md"
HEAD = "ab12ab12ab12ab12ab12ab12ab12ab12ab12ab12"
OLD = "cd34cd34cd34cd34cd34cd34cd34cd34cd34cd34"
OPUS = "Reviewer: claude-opus-5-6"
NEON = "Reviewer: gemini-4-neon"
FB = "Fallback: Claude has no allowance"


class ReviewCommentFormatTests(unittest.TestCase):
    def setUp(self):
        self.fmt = runpy.run_path(str(HARNESS_DIR / "review-comment-format.py"))
        self.gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))

    def test_valid_pass_layouts_succeed(self):
        cases = [
            f"PASS\n{OPUS}\n\nReviewed commit: {HEAD}\n\nNo findings.",
            f"PASS\n{NEON}\n{FB}\n\nReviewed commit {HEAD}",
        ]
        for body in cases:
            with self.subTest(body=body):
                ok, detail = self.fmt["check_verdict"](body, HEAD)
                self.assertTrue(ok, detail)

    def test_invalid_headers_and_reviewed_commit_fail(self):
        bad = [
            ("", "no verdict"),
            (f"\nPASS\n{OPUS}\n\nReviewed commit: {HEAD}", "line 1"),
            (f"PASS \n{OPUS}\n\nReviewed commit: {HEAD}", "line 1"),
            (f"PASS\n\nReviewed commit: {HEAD}", "Reviewer"),
            (f"PASS\nReviewer: claude-sonnet-5-5\n\nReviewed commit: {HEAD}", "Reviewer"),
            (f"PASS\nReviewer: Claude Opus 5.6\n\nReviewed commit: {HEAD}", "Reviewer"),
            (f"PASS\n{NEON}\n\nReviewed commit: {HEAD}", "Fallback"),
            (f"PASS\n{NEON}\nFallback: quota\n\nReviewed commit: {HEAD}", "Fallback"),
            (f"PASS\n{OPUS}\n{FB}\nReviewed commit: {HEAD}", "Fallback"),
            (f"PASS\n{OPUS}\n\nNo commit line.", "Reviewed commit"),
            (f"PASS\n{OPUS}\n\nReviewed commit: ab12ab1", "Reviewed commit"),
            (f"PASS\n{OPUS}\n\n```\nReviewed commit: {HEAD}\n```", "Reviewed commit"),
            (f"PASS\n{OPUS}\n\n<!-- Reviewed commit: {HEAD} -->", "Reviewed commit"),
            (f"PASS\n{OPUS}\n\n  Reviewed commit: {HEAD}", "Reviewed commit"),
            (f"PASS\n{OPUS}\n\nReviewed commit: {OLD}\nNow {HEAD}", HEAD),
        ]
        for body, needle in bad:
            with self.subTest(needle=needle, body=body):
                ok, detail = self.fmt["check_verdict"](body, HEAD)
                self.assertFalse(ok)
                self.assertIn(needle, detail)

    def test_changes_needed_layout_and_findings_validation(self):
        valid = (
            f"CHANGES NEEDED\n{OPUS}\n\nReviewed commit: {OLD}\n\n"
            "## Findings\n\n1. `scripts/harness/check-merge-gates.py:33-39` fails.\n"
        )
        ok, detail = self.fmt["check_verdict"](valid, HEAD)
        self.assertFalse(ok)
        self.assertIn("CHANGES NEEDED", detail)
        base = f"CHANGES NEEDED\n{OPUS}\n\nReviewed commit: {HEAD}"
        malformed = [
            (base, "## Findings"),
            (f"{base}\n\n## Findings\n\nNone.", "backtick"),
            (f"{base}\n\n## Findings\n\n1. scripts/a.py:4 bug", "backtick"),
            (f"{base}\n\n## Findings\n\n1. `PLAN:41` bug", "backtick"),
            (f"{base}\n\n## Findings\n\n1. `scripts/a.py` bug", "backtick"),
            (f"{base}\n\n## Findings\n\n1. `scripts/a.py:0` bug", "backtick"),
            (f"{base}\n\n## Findings\n\n1. `scripts/a.py:8-3` bug", "backtick"),
        ]
        for body, needle in malformed:
            with self.subTest(body=body):
                ok, detail = self.fmt["check_verdict"](body, HEAD)
                self.assertFalse(ok)
                self.assertIn(needle, detail)

    def test_gate_one_uses_format_checker_while_legacy_checker_remains(self):
        pr = json.loads((FIXTURES / "pr-view.json").read_text(encoding="utf-8"))
        c = {"authorAssociation": "OWNER", "createdAt": "2026-12-15T12:00:00Z"}
        pr["comments"] = [c | {"body": f"PASS\n\nReviewed commit: {HEAD}"}]
        log_text = (FIXTURES / "run-log.jsonl").read_text(encoding="utf-8")
        facts = {
            "pr": pr,
            "checks": json.loads((FIXTURES / "pr-checks.json").read_text(encoding="utf-8")),
            "run_log": [json.loads(x) for x in log_text.splitlines()],
            "reviews": [],
            "template": TEMPLATE.read_text(encoding="utf-8"),
        }
        self.assertFalse(self.gates["evaluate_gates"](facts)["review verdict"][0])
        self.assertTrue(self.gates["check_verdict"](f"PASS\n\nReviewed commit {HEAD}", HEAD)[0])


if __name__ == "__main__":
    unittest.main()
