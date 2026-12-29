import contextlib
import copy
import io
import json
import runpy
import subprocess  # nosec B404
import unittest
from pathlib import Path
from unittest import mock

DIR = Path(__file__).resolve().parent
FIX = DIR / "fixtures" / "merge-gates"
C, R = "- **Corrects a defect from PR:**", "- **Reverts PR:**"


def pair(left: str, right: str = "none") -> str:
    return f"{C} {left}\n{R} {right}"


class PrProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.mod = runpy.run_path(str(DIR / "pr-provenance.py"))
        self.gates = runpy.run_path(str(DIR / "check-merge-gates.py"))

    def test_provenance_validation_and_cited_pr_states(self):
        st = {5: {"state": "MERGED"}, 6: {"state": "OPEN"}, 8: {"state": "MERGED"}}
        cases = [
            (f"{pair('none', 'None')}\n\nCloses #46.", ""),
            (pair("#5"), ""),
            (pair("#5, #8", "#5"), ""),
            ("", "Corrects"),
            (f"{C} none", "Reverts PR"),
            (f"{C}\n{R} none", "Corrects"),
            (f"{C} none\n{pair('#5')}", "duplicate"),
            (pair("PR 5"), "none or #"),
            (pair("#10"), "#10"),
            (f"{C} none\n  stray words\n{R} none", "stray"),
            (f"{C} #5\n\n  - #14\n{R} none", "stray"),
            (pair("#999"), "not found"),
            (pair("#6"), "OPEN"),
            (pair("none", "#6"), "OPEN"),
        ]
        cases += [(pair(x), "unique positive") for x in ("#5, #5", "#0")]
        for body, err in cases:
            with self.subTest(err=err):
                ok, detail = self.mod["check_provenance"]({"number": 10, "body": body}, st.get)
                self.assertEqual(ok, not err, detail)
                self.assertIn(err.lower(), detail.lower())

    def test_read_cited_prs_uses_read_gh_and_skips_none(self):
        calls, fn = [], self.mod["read_cited_prs"]

        def fake_gh(*args: str) -> str:
            calls.append(args)
            if args[2] == "99":
                raise ValueError("gh pr view failed: Could not resolve to a PullRequest")
            return json.dumps({"number": int(args[2]), "state": "MERGED"})

        self.assertEqual((fn({"number": 10, "body": pair("none")}, fake_gh), calls), ({}, []))
        res = fn({"number": 10, "body": pair("#5", "#99")}, fake_gh)
        self.assertEqual((res, len(calls)), ({5: {"number": 5, "state": "MERGED"}, 99: None}, 2))
        with self.assertRaises(ValueError):
            fn(
                {"number": 10, "body": pair("#5")},
                lambda *_: (_ for _ in ()).throw(ValueError("502")),
            )

    def test_gate_nine_in_evaluate_gates_and_cli_without_mutating_facts(self):
        pr = json.loads((FIX / "pr-view.json").read_text(encoding="utf-8"))
        pr["body"] = pr["body"].replace(f"{C} none", f"{C} #5")
        facts = {"pr": pr, "checks": [], "run_log": [], "reviews": [], "template": ""}
        facts["cited_prs"] = {5: {"state": "MERGED"}}
        before = copy.deepcopy(facts)
        self.assertTrue(self.gates["evaluate_gates"](facts)["provenance"][0])
        self.assertEqual(facts, before)
        chk = (FIX / "pr-checks.json").read_text(encoding="utf-8")
        rep = {"view": json.dumps(pr), "checks": chk, "5": '{"state":"OPEN"}'}

        def run_cmd(cmd: list[str], **_: object) -> subprocess.CompletedProcess:
            out = rep.get(cmd[2], "[]" if "reviews" in cmd[2] else "")
            return subprocess.CompletedProcess(cmd, 0, out, "")

        for state, code, msg in (
            ("OPEN", 1, "FAIL 9. provenance: cited PR #5 is not merged (state: OPEN)"),
            ("MERGED", 0, "PASS 9. provenance: verified #5"),
        ):
            rep["5"] = json.dumps({"number": 5, "state": state})
            with (
                mock.patch.object(subprocess, "run", side_effect=run_cmd),
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                got = self.gates["main"](["10"], run_log=FIX / "run-log.jsonl")
            self.assertEqual((got, msg in out.getvalue()), (code, True), out.getvalue())


if __name__ == "__main__":
    unittest.main()
