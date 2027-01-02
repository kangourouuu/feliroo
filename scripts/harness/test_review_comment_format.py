import runpy
import unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent
HEAD, OLD = "ab12" * 10, "cd34" * 10
OPUS, NEON = "Reviewer: claude-opus-5-6", "Reviewer: gemini-4-neon"
FB = "Fallback: Claude has no allowance"


class ReviewCommentFormatTests(unittest.TestCase):
    def setUp(self):
        self.fmt = runpy.run_path(str(DIR / "review-comment-format.py"))
        self.gates = runpy.run_path(str(DIR / "check-merge-gates.py"))

    def test_verdict_headers_and_findings_validation(self):
        def p(mid: str, tail: str = f"\nReviewed commit: {HEAD}") -> str:
            return f"PASS\n{mid}\n{tail}"

        cn = f"CHANGES NEEDED\n{OPUS}\n\nReviewed commit: {OLD}"
        f = "\n\n## Findings\n\n"
        cases = [(p(OPUS, f"\nReviewed commit: {HEAD}\n\nNo findings."), "")]
        cases += [(p(f"{NEON}\n{FB}", f"\nReviewed commit {HEAD}"), ""), ("", "no verdict")]
        cases += [(p(OPUS, f"\nReviewed commit: {HEAD}\n\n{FB}"), ""), (cn, "## Findings")]
        cases += [(p(OPUS, f"\n```\n{FB}\n```\nReviewed commit: {HEAD}"), "")]
        cases += [(f"\n{p(OPUS)}", "line 1")]
        cases += [(f"PASS \n{OPUS}\n\nReviewed commit: {HEAD}", "line 1")]
        cases += [(f"PASS\n\nReviewed commit: {HEAD}", "Reviewer"), (p(NEON), "Fallback")]
        bad_rev = ("claude-sonnet-5-5", "Claude Opus 5.6")
        cases += [(p(f"Reviewer: {r}"), "Reviewer") for r in bad_rev]
        cases += [(p(f"{NEON}\nFallback: quota"), "Fallback")]
        cases += [(p(OPUS, f"\nReviewed commit: {OLD}\nNow {HEAD}"), HEAD)]
        cases += [(f"{cn}{f}1. `scripts/a.py:33-39`.", "CHANGES NEEDED")]
        bad_fb = (FB, f"\n{FB}", f"<!-- -->{FB}", f"<!-- note\n-->\n{FB}")
        cases += [(p(f"{OPUS}\n{t}"), "Fallback") for t in bad_fb]
        cn_fb = f"CHANGES NEEDED\n{OPUS}\n\n{FB}\nReviewed commit: {OLD}{f}1. `a.py:1`."
        cases.append((cn_fb, "Fallback"))
        rc = f"Reviewed commit: {HEAD}"
        bad_c = ("No commit.", "Reviewed commit: ab12ab1", f"```\n{rc}\n```")
        bad_c += (f"<!-- {rc} -->", f"  {rc}")
        bad_f = ("None.", "1. a.py:4", "1. `PLAN:41`", "1. `a.py`", "1. `a.py:0`", "1. `a.py:8-3`")
        cases += [(p(OPUS, f"\n{t}"), "Reviewed commit") for t in bad_c]
        cases += [(f"{cn}{f}{item} bug", "backtick") for item in bad_f]
        for body, err in cases:
            with self.subTest(err=err):
                ok, detail = self.fmt["check_verdict"](body, HEAD)
                self.assertEqual(ok, not err and "CHANGES NEEDED" not in body, detail)
                self.assertIn(err, detail)

    def test_pass_accepts_rules_read_line_directly_after_reviewed_commit(self):
        verdict = f"PASS\n{OPUS}\n\nReviewed commit: {HEAD}\nRules read: plan-evidence-rules.md"
        ok, detail = self.fmt["check_verdict"](verdict, HEAD)
        self.assertTrue(ok, detail)
        self.assertEqual(detail, f"PASS on {HEAD}")

    def test_gate_one_uses_format_checker_while_legacy_checker_remains(self):
        c = {"authorAssociation": "OWNER", "createdAt": "1"}
        c["body"] = f"PASS\n\nReviewed commit: {HEAD}"
        pr = {"baseRefName": "develop", "headRefOid": HEAD, "title": "[c] S", "body": ""}
        pr |= {"commits": [], "comments": [c], "files": [], "changedFiles": 0}
        facts = {"pr": pr, "checks": [], "run_log": [], "reviews": [], "template": ""}
        self.assertFalse(self.gates["evaluate_gates"](facts)["review verdict"][0])
        self.assertTrue(self.gates["check_verdict"](f"PASS\n\nReviewed commit {HEAD}", HEAD)[0])


if __name__ == "__main__":
    unittest.main()
