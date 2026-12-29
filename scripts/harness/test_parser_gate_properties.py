import json
import random
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent
RULE_SPEC = DIR / "rule-spec.py"
SPEC_CHECK = DIR / "spec-check.py"
HEAD, OLD = "ab12" * 10, "cd34" * 10
RB = "https://github.com/kangourouuu/feliroo/actions/runs"
C, R = "- **Corrects a defect from PR:**", "- **Reverts PR:**"


class ParserGatePropertyTests(unittest.TestCase):
    def setUp(self):
        self.prov = runpy.run_path(str(DIR / "pr-provenance.py"))
        self.ev = runpy.run_path(str(DIR / "pr-body-evidence.py"))

    def test_pr_provenance_exhaustive_grammar_and_context(self):
        states = {
            1: {"state": "MERGED"},
            5: {"state": "MERGED"},
            6: {"state": "OPEN"},
            8: {"state": "MERGED"},
            10: {"state": "MERGED"},
        }
        valid_vals = ("none", "None", "NONE", "#1", " #5 ", "#1, #5", "#1,#5,#8", "#5 ,  #8")
        for left in valid_vals:
            for right in ("none", "#5"):
                body = f"{C} {left}\n{R} {right}\n"
                with self.subTest(left=left, right=right):
                    ok, _ = self.prov["check_provenance"]({"number": 99, "body": body}, states.get)
                    self.assertTrue(ok)

        invalid_vals = (
            "",
            "0",
            "#0",
            "#5, #0",
            "#5, #5",
            "5",
            "PR 5",
            "#5 #8",
            "#5,",
            ", #5",
            "none, #5",
            "#-1",
            "#abc",
        )
        for bad in invalid_vals:
            for body in (f"{C} {bad}\n{R} none", f"{C} none\n{R} {bad}"):
                with self.subTest(bad=bad):
                    self.assertFalse(
                        self.prov["check_provenance"]({"number": 99, "body": body}, states.get)[0]
                    )

        edge_bad = [
            f"{C} #10\n{R} none",
            f"{C} none\n{R} #10",
            f"{C} none\n{C} #5\n{R} none",
            f"{C} none\n{R} none\n{R} #5",
            f"```\n{C} none\n{R} none\n```",
            f"<!-- {C} none -->\n{R} none",
            f"{C} none\nstray text\n{R} none",
            f"{C} none\n```\nstray\n```\n{R} none",
            f"{C} #5\n\n  - #14\n{R} none",
            f"{C} #5\n\n  1. #14\n{R} none",
            f"{C} #6\n{R} none",
            f"{C} #999\n{R} none",
        ]
        for body in edge_bad:
            with self.subTest(body=body):
                self.assertFalse(
                    self.prov["check_provenance"]({"number": 10, "body": body}, states.get)[0]
                )

        edge_ok = [
            f"{C} none\n## What changes\nText.\n{R} none",
            f"{C} none\n- **Note:** ok\n{R} none",
            f"{C} #5\n\nPlain paragraph.\n{R} none",
            f"{C} #5\n\n  - note without pr ref\n{R} none",
            f"{C} #5\n\n```\nstray\n```\n{R} none",
        ]
        for body in edge_ok:
            with self.subTest(body=body):
                self.assertTrue(
                    self.prov["check_provenance"]({"number": 10, "body": body}, states.get)[0]
                )

    def test_pr_body_evidence_seeded_properties_and_crlf(self):
        checks = [
            {"name": "harness-checks", "bucket": "pass", "link": f"{RB}/111111/job/1"},
            {"name": "code-evidence", "bucket": "pass", "link": f"{RB}/222222/job/2"},
        ]
        for cmd in ("python3 -m unittest", "pytest -q", "unittest discover"):
            b_cmd = f"Head commit: `{HEAD}`\n\n## Proof it works\n\n{cmd}\n\n111111 222222\n"
            ok, _ = self.ev["check_evidence"]({"headRefOid": HEAD, "body": b_cmd}, checks)
            self.assertTrue(ok)

        rng = random.Random(123)  # nosec B311
        labels = ("Head commit:", "- Head commit:", "- **Head commit:**")
        cmds = ("python3 -m unittest", "pytest -q", "unittest discover")
        for trial in range(30):
            lbl = rng.choice(labels)
            head_tok = rng.choice((f"`{OLD}`", OLD[:7], f"`{HEAD}`", "<!-- inline -->"))
            fence_mark = rng.choice(("```", "~~~~", "- ```"))
            body = (
                f"<!-- inline Head commit: `{OLD}` -->\n"
                f"<!-- multi\nHead commit: `{OLD}`\n## Proof it works\n-->\n"
                f"{fence_mark}\nHead commit: `{OLD}`\n## Proof it works\n111111\n"
                f"{fence_mark.removeprefix('- ')}\n"
                f"{lbl} {head_tok}\n"
                f"Public GitHub Actions runs on `{OLD}`:\n\n"
                f"## Proof it works\n\n{rng.choice(cmds)}\n"
            )
            refreshed = self.ev["refresh_body"](body, HEAD, checks)
            self.assertEqual(self.ev["refresh_body"](refreshed, HEAD, checks), refreshed)
            self.assertTrue(
                self.ev["check_evidence"]({"headRefOid": HEAD, "body": refreshed}, checks)[0],
                f"trial {trial}",
            )
            self.assertIn(f"<!-- inline Head commit: `{OLD}` -->", refreshed)
            self.assertIn(f"<!-- multi\nHead commit: `{OLD}`", refreshed)
            self.assertIn(f"{fence_mark}\nHead commit: `{OLD}`", refreshed)

            crlf_body = body.replace("\n", "\r\n")
            crlf_refreshed = self.ev["refresh_body"](crlf_body, HEAD, checks)
            self.assertIn("\r\n", crlf_refreshed)
            self.assertEqual(self.ev["refresh_body"](crlf_refreshed, HEAD, checks), crlf_refreshed)
            self.assertEqual(
                self.ev["check_evidence"]({"headRefOid": HEAD, "body": crlf_refreshed}, checks)[0],
                True,
            )

        unclosed = f"<!-- unclosed\nHead commit: `{OLD}`\n\n## Proof it works\n\nunittest\n"
        bad_ev = self.ev["check_evidence"]({"headRefOid": HEAD, "body": unclosed}, checks)
        self.assertFalse(bad_ev[0])
        unclosed_ref = self.ev["refresh_body"](unclosed, HEAD, checks)
        self.assertIn(f"Head commit: `{HEAD}`", unclosed_ref)
        self.assertTrue(
            self.ev["check_evidence"]({"headRefOid": HEAD, "body": unclosed_ref}, checks)[0]
        )

    def test_rule_spec_backtick_runs_zero_through_six_pass_spec_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for run_len in range(7):
                ticks = "`" * run_len
                comment_body = (
                    f"CHANGES NEEDED\nReviewer: claude-opus-5-6\n{ticks}md\n"
                    f"**Status:** DONE\n<placeholder> TBD\n## Business rule\n{ticks}"
                )
                comments = root / f"comments_{run_len}.json"
                spec_path = root / f"spec_{run_len}.md"
                row = {"authorAssociation": "OWNER", "createdAt": "1", "body": comment_body}
                comments.write_text(json.dumps({"comments": [row]}), encoding="utf-8")
                res = subprocess.run(  # nosec B603
                    [
                        sys.executable,
                        str(RULE_SPEC),
                        str(comments),
                        "--pr",
                        "38",
                        "--base-commit",
                        HEAD,
                        "--output",
                        str(spec_path),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                spec_text = spec_path.read_text(encoding="utf-8")
                expected_fence = "`" * max(4, run_len + 1)
                self.assertIn(f"\n{expected_fence}\nCHANGES NEEDED", spec_text)
                chk = subprocess.run(  # nosec B603
                    [sys.executable, str(SPEC_CHECK), str(spec_path), "--kind", "spec"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                self.assertEqual(chk.returncode, 0, chk.stdout + chk.stderr)


if __name__ == "__main__":
    unittest.main()
