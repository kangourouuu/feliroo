import contextlib
import importlib.util
import io
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

CI_SCRIPT = Path(__file__).resolve().with_name("merge-gates-ci.py")
HEAD = "a" * 40
OLD_HEAD = "b" * 40


def load_ci_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("merge_gates_ci", CI_SCRIPT)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {CI_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def absent_verdict(ci: ModuleType) -> tuple[bool, str]:
    return ci.gate["review_format"]["check_verdict"]("", HEAD)


def absent_approval(ci: ModuleType) -> tuple[bool, str]:
    pr = {"author": {"login": "someone-else"}, "headRefOid": HEAD}
    return ci.gate["approval_review"]["decide_approval"](pr, [])


def gates(verdict: tuple[bool, str], approval: tuple[bool, str], **others) -> dict:
    results = {
        "review verdict": verdict,
        "base branch": (True, "merges cleanly into origin/develop"),
        "title and commits": (True, "format is correct"),
        "PR template": (True, "every section is filled"),
        "checks": (True, "3 checks are green"),
        "quality gate": (True, "harness-checks passed"),
        "user approval": approval,
        "worker reports": (True, "not checked in CI"),
        "provenance": (True, "no cited PR"),
        "pr evidence": (True, "evidence is complete"),
        "evaluation": (True, "not checked in CI"),
    }
    return results | others


class WaitingExitCodeTest(unittest.TestCase):
    def run_main(self, results: dict) -> tuple[int, str]:
        ci = load_ci_module()
        output = io.StringIO()
        with (
            mock.patch.object(ci, "build_facts", return_value={}),
            mock.patch.dict(ci.gate, {"evaluate_gates": lambda _facts: results}),
            contextlib.redirect_stdout(output),
        ):
            code = ci.main(["7"])
        return code, output.getvalue()

    def test_no_verdict_and_no_owner_approval_waits_with_exit_zero(self):
        ci = load_ci_module()
        code, out = self.run_main(gates(absent_verdict(ci), absent_approval(ci)))
        self.assertEqual(code, 0)
        self.assertNotIn("FAIL 1. review verdict", out)
        self.assertNotIn("FAIL 7. user approval", out)

    def test_waiting_gates_are_printed_as_waiting_lines(self):
        ci = load_ci_module()
        code, out = self.run_main(gates(absent_verdict(ci), absent_approval(ci)))
        self.assertEqual(code, 0)
        self.assertRegex(out, r"(?m)^WAITING 1\. review verdict: no verdict comment$")
        self.assertRegex(
            out,
            r"(?m)^WAITING 7\. user approval: no review by kangourouuu on GitHub$",
        )

    def test_missing_owner_approval_with_a_verdict_waits_with_exit_zero(self):
        ci = load_ci_module()
        verdict = (True, f"PASS on {HEAD}")
        code, out = self.run_main(gates(verdict, absent_approval(ci)))
        self.assertEqual(code, 0)
        self.assertRegex(out, r"(?m)^WAITING 7\. user approval: no review by kangourouuu")

    def test_missing_approval_with_a_note_still_waits(self):
        approval = (False, "no review by kangourouuu on GitHub; touches guardrail path x")
        code, _ = self.run_main(gates((True, f"PASS on {HEAD}"), approval))
        self.assertEqual(code, 0)

    def test_verdict_on_an_older_head_still_exits_one(self):
        ci = load_ci_module()
        older = "PASS\n" + ci.gate["review_format"]["OPUS"] + f"\nReviewed commit {OLD_HEAD}"
        verdict = ci.gate["review_format"]["check_verdict"](older, HEAD)
        code, out = self.run_main(gates(verdict, absent_approval(ci)))
        self.assertEqual(code, 1)
        self.assertRegex(out, r"(?m)^FAIL 1\. review verdict: the newest PASS does not name")

    def test_malformed_verdict_still_exits_one(self):
        ci = load_ci_module()
        verdict = ci.gate["review_format"]["check_verdict"]("PASS", HEAD)
        code, out = self.run_main(gates(verdict, absent_approval(ci)))
        self.assertEqual(code, 1)
        self.assertIn("FAIL 1. review verdict: line 2 must be", out)

    def test_changes_needed_from_a_trusted_reviewer_exits_one(self):
        ci = load_ci_module()
        body = (
            "CHANGES NEEDED\n"
            f"{ci.gate['review_format']['OPUS']}\n"
            f"Reviewed commit {HEAD}\n"
            "## Findings\n"
            "- `scripts/harness/merge-gates-ci.py:1` the rejected verdict is not reported.\n"
        )
        pr = {"comments": [{"authorAssociation": "OWNER", "createdAt": "1", "body": body}]}
        verdict = ci.gate["review_format"]["check_verdict"](ci.gate["newest_verdict"](pr), HEAD)
        code, out = self.run_main(gates(verdict, absent_approval(ci)))
        self.assertEqual(code, 1)
        self.assertRegex(
            out, r"(?m)^FAIL 1\. review verdict: the newest verdict is CHANGES NEEDED$"
        )

    def test_real_failing_gate_with_a_missing_verdict_still_exits_one(self):
        ci = load_ci_module()
        code, out = self.run_main(
            gates(
                absent_verdict(ci),
                absent_approval(ci),
                **{"PR template": (False, "missing or empty: ['Why']")},
            )
        )
        self.assertEqual(code, 1)
        self.assertIn("FAIL 4. PR template: missing or empty", out)

    def test_failing_checks_with_verdict_and_approval_present_exits_one(self):
        verdict = (True, f"PASS on {HEAD}")
        approval = (True, "kangourouuu approved the head on GitHub")
        code, out = self.run_main(
            gates(verdict, approval, checks=(False, "not green: [code-evidence]"))
        )
        self.assertEqual(code, 1)
        self.assertIn("FAIL 5. checks: not green", out)

    def test_author_cannot_approve_is_not_waiting(self):
        approval = (False, "the PR author is kangourouuu, so the owner cannot approve it")
        code, _ = self.run_main(gates((False, "no verdict comment"), approval))
        self.assertEqual(code, 1)

    def test_owner_approval_on_an_older_commit_is_not_waiting(self):
        approval = (False, f"the newest review by kangourouuu is on {OLD_HEAD}, not the head")
        code, _ = self.run_main(gates((True, f"PASS on {HEAD}"), approval))
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
