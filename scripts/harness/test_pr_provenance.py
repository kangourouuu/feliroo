import contextlib
import copy
import io
import json
import runpy
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "merge-gates"
TEMPLATE = HARNESS_DIR.parents[1] / ".github" / "pull_request_template.md"
CAUSE = "- **Corrects a defect from PR:**"
REVERTS = "- **Reverts PR:**"


class PrProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.mod = runpy.run_path(str(HARNESS_DIR / "pr-provenance.py"))
        self.gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))

    def test_valid_provenance_passes_with_injected_lookup(self):
        cases = [
            f"{CAUSE} none\n{REVERTS} None\n\nCloses #46.",
            f"{CAUSE} #5\n{REVERTS} none",
            f"{CAUSE} #5, #12\n{REVERTS} #20",
        ]
        for body in cases:
            with self.subTest(body=body):
                ok, detail = self.mod["check_provenance"](
                    {"number": 10, "body": body}, lambda n: {"number": n, "state": "MERGED"}
                )
                self.assertTrue(ok, detail)

    def test_invalid_provenance_and_cited_pr_states_fail(self):
        states = {5: {"state": "MERGED"}, 6: {"state": "OPEN"}, 7: {"state": "CLOSED"}}
        bad = [
            ("", "Corrects a defect from PR"),
            (f"{CAUSE} none", "Reverts PR"),
            (f"{CAUSE}\n{REVERTS} none", "Corrects a defect from PR"),
            (f"{CAUSE} none\n{CAUSE} #5\n{REVERTS} none", "duplicate"),
            (f"{CAUSE} #5, #5\n{REVERTS} none", "duplicate"),
            (f"{CAUSE} #0\n{REVERTS} none", "positive"),
            (f"{CAUSE} PR 5\n{REVERTS} none", "none or #"),
            (f"{CAUSE} #10\n{REVERTS} none", "#10"),
            (f"{CAUSE} none\n  stray words\n{REVERTS} none", "stray"),
            (f"{CAUSE} #5\n\n  - #14\n{REVERTS} none", "stray"),
            (f"{CAUSE} #999\n{REVERTS} none", "not found"),
            (f"{CAUSE} #6\n{REVERTS} none", "OPEN"),
            (f"{CAUSE} none\n{REVERTS} #7", "CLOSED"),
        ]
        for body, needle in bad:
            with self.subTest(needle=needle, body=body):
                ok, detail = self.mod["check_provenance"]({"number": 10, "body": body}, states.get)
                self.assertFalse(ok)
                self.assertIn(needle.lower(), detail.lower())

    def test_read_cited_prs_uses_read_gh_and_skips_none(self):
        calls = []

        def fake_gh(*args: str) -> str:
            calls.append(args)
            if args[2] == "99":
                raise ValueError("gh pr view failed: Could not resolve to a PullRequest")
            return json.dumps({"number": int(args[2]), "state": "MERGED"})

        pr_none = {"number": 10, "body": f"{CAUSE} none\n{REVERTS} none"}
        self.assertEqual(self.mod["read_cited_prs"](pr_none, fake_gh), {})
        self.assertEqual(calls, [])
        res = self.mod["read_cited_prs"](
            {"number": 10, "body": f"{CAUSE} #5\n{REVERTS} #99"}, fake_gh
        )
        self.assertEqual(res, {5: {"number": 5, "state": "MERGED"}, 99: None})
        self.assertEqual(len(calls), 2)
        with self.assertRaises(ValueError):
            self.mod["read_cited_prs"](
                {"number": 10, "body": f"{CAUSE} #5\n{REVERTS} none"},
                lambda *_: (_ for _ in ()).throw(ValueError("HTTP 502")),
            )

    def test_gate_nine_in_evaluate_gates_and_cli_without_mutating_facts(self):
        pr = json.loads((FIXTURES / "pr-view.json").read_text(encoding="utf-8"))
        pr["body"] = pr["body"].replace(f"{CAUSE} none", f"{CAUSE} #5")
        log_text = (FIXTURES / "run-log.jsonl").read_text(encoding="utf-8")
        facts = {
            "pr": pr,
            "checks": json.loads((FIXTURES / "pr-checks.json").read_text(encoding="utf-8")),
            "run_log": [json.loads(x) for x in log_text.splitlines()],
            "reviews": [],
            "template": TEMPLATE.read_text(encoding="utf-8"),
            "cited_prs": {5: {"state": "MERGED"}},
        }
        before = copy.deepcopy(facts)
        results = self.gates["evaluate_gates"](facts)
        self.assertEqual(facts, before)
        self.assertTrue(results["provenance"][0])
        replies = {
            "view": (0, json.dumps(pr), ""),
            "checks": (0, (FIXTURES / "pr-checks.json").read_text(encoding="utf-8"), ""),
            "repos/kangourouuu/feliroo/pulls/10/reviews": (0, "[]", ""),
            "repos/{owner}/{repo}/pulls/10/files?per_page=100": (0, "", ""),
            "--write-tree": (0, "t\n", ""),
            "5": (0, json.dumps({"number": 5, "state": "OPEN"}), ""),
        }
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run-log.jsonl"
            log.write_text(log_text, encoding="utf-8")
            with (
                mock.patch.object(
                    subprocess,
                    "run",
                    side_effect=lambda c, **_: subprocess.CompletedProcess(c, *replies[c[2]]),
                ),
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                code = self.gates["main"](["10"], run_log=log)
        self.assertEqual(code, 1)
        self.assertIn("FAIL 9. provenance:", out.getvalue())


if __name__ == "__main__":
    unittest.main()
