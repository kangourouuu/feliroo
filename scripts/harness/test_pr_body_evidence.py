import contextlib
import io
import json
import runpy
import subprocess  # nosec B404
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().with_name("pr-body-evidence.py")
HEAD, OLD = "ab12" * 10, "cd34" * 10
RB = "https://github.com/kangourouuu/feliroo/actions/runs"
RUN_HC, RUN_CE = f"{RB}/52314287394/job/1", f"{RB}/52314287400/job/2"


def body_of(head_line: str = f"Head commit: `{HEAD}`", proof: str | None = None) -> str:
    sec = f"    $ pytest -q\n\n- harness-checks: {RUN_HC}\n- code-evidence: {RUN_CE}"
    return f"## What\n\nX.\n\n## Proof it works\n\n{head_line}\n\n{proof or sec}\n\n## End\n"


def chk(name: str, link: str, bucket: str = "pass") -> dict:
    return {"name": name, "bucket": bucket, "link": link}


CHECKS = [chk("harness-checks", RUN_HC), chk("code-evidence", RUN_CE), chk("merge-gates", "")]


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.mod = SimpleNamespace(**runpy.run_path(str(SCRIPT_PATH)))

    def test_accepts_head_commit_forms_and_proof_variants(self):
        lbls = [f"{p} `{HEAD}`" for p in ("Head commit:", "- Head commit:", "- **Head commit:**")]
        p1, p2 = "```sh\npython3\n```\n52314287394", "    pytest\n52314287394"
        prfs = (p1, p2, "unittest discover\n52314287394")
        for b in [body_of(a, f"{p} 52314287400") for a in lbls for p in prfs]:
            self.assertTrue(self.mod.check_evidence({"headRefOid": HEAD, "body": b}, CHECKS)[0])

    def test_rejects_bad_head_proof_runs_and_malformed_inputs(self):
        runs, b0 = "52314287394\n52314287400\n", body_of()
        body = body_of(proof="pytest\n\n52314287394")
        hc, h0 = "Head commit:", f"Head commit: `{HEAD}`"
        bad = [
            (body_of(f"{h0}\n{hc} `{OLD}`"), OLD),
            (f"{h0}\n\n## How it works\n\npytest\n\n{runs}", "Proof it works"),
            (f"```\n## Proof it works\npytest\n```\n{h0}\n{runs}", "Proof"),
            (f"## What\npython3\n## Proof it works\n{h0}\n# N\n{runs}", "Proof"),
            (body_of(f"<!-- a --> <!-- b\n{hc} `{OLD}`\n-->"), "missing Head commit"),
        ]
        bad += [(body_of(s), "Head commit") for s in ("", f"```\n{h0}\n```", f"<!-- {h0} -->")]
        bad += [(body_of(h), "backtick") for h in (f"{hc} {HEAD}", f"{hc} `ab12ab1`")]
        bad += [(body_of(f"{p}{hc} `{OLD}`"), OLD) for p in ("", "<!-- note --> ", "<!-- m\n--> ")]
        bad += [(body + s, "52314287400") for s in ("\n<!-- 52314287400 -->", "\n9523142874001")]
        bad_in = [({"headRefOid": HEAD, "body": b}, CHECKS, exp) for b, exp in bad]
        bad_in += [({"headRefOid": HEAD, "body": b0}, c, "list of") for c in ("bad", ["bad"])]
        pr1 = [("x", "JSON"), ({"body": None}, "PR body"), ({"body": b0}, "PR headRefOid")]
        pr2 = [({"body": b0, "headRefOid": 123}, "PR headRefOid")]
        bad_in += [(p, CHECKS, e) for p, e in pr1 + pr2]
        bad_in.append(({"headRefOid": "s", "body": b0}, CHECKS, "40-character"))
        for pr, row, exp in bad_in:
            ok, d = self.mod.check_evidence(pr, row)
            self.assertEqual((ok, exp in d), (False, True), d)
        sub = [chk("harness-checks", f"{RB}/1/job/1", "fail"), CHECKS[0], chk("code-evidence", "x")]
        self.assertTrue(self.mod.check_evidence({"headRefOid": HEAD, "body": body}, sub)[0])

    def test_refresh_body_preserves_trailing_text_comments_and_fences(self):
        ho, hn = f"Head commit: `{OLD}`", f"Head commit: `{HEAD}`"
        body = (
            f"- **Head commit:** `{OLD}`\n\nPublic GitHub Actions runs on `{OLD}`:\n\n"
            f"## Proof it works\n\n    $ python3\n\n- harness-checks: {RUN_HC}\n\n## End\nKeep.\n"
        )
        once = self.mod.refresh_body(body, HEAD, CHECKS)
        wants = (f"- **Head commit:** `{HEAD}`", f"on `{HEAD}`:", "52314287400", "Keep.")
        ok_o = self.mod.check_evidence({"headRefOid": HEAD, "body": once}, CHECKS)[0]
        self.assertTrue(ok_o and once.count("52314287394") == 1 and all(w in once for w in wants))
        self.assertEqual(once, self.mod.refresh_body(once, HEAD, CHECKS))
        added = self.mod.refresh_body("## What changes\n\nText.\n\n", HEAD, CHECKS)
        ok_a = all(w in added for w in (hn, "## Proof it works", "52314287394"))
        self.assertEqual((ok_a, self.mod.refresh_body(added, HEAD, CHECKS)), (True, added))
        self.assertRaises(TypeError, self.mod.refresh_body, None, HEAD, CHECKS)
        self.assertRaises(ValueError, self.mod.refresh_body, "x", "short", CHECKS)
        tail = body_of(f"{ho} (verified with `python3 -m unittest`)", "52314287394 52314287400")
        self.assertTrue(self.mod.check_evidence({"headRefOid": OLD, "body": tail}, CHECKS)[0])
        open_c = f"{ho} <!-- note\nhidden `{OLD}`\n-->"
        fenced = f"```\n{ho}\n```\n~~~\n## Proof it works\n~~~\n## Proof it works\n\npytest\n"
        cases = [
            (tail, f"{hn} (verified with `python3 -m unittest`)", 1),
            (body_of(open_c), open_c.replace(OLD, HEAD, 1), 1),
            (body_of("Head commit: <!-- note\n-->"), f"{hn} <!-- note", 1),
            (body_of(f"<!-- a --> <!-- b\n{ho}\n-->"), f"<!-- a --> <!-- b\n{ho}\n-->", 2),
            (fenced, f"```\n{ho}\n```", 2),
        ]
        cases += [(body_of(f"{p}{ho}"), f"{p}{hn}", 1) for p in ("<!-- note --> ", "<!-- m\n--> ")]
        for raw, exp, cnt in cases:
            out = self.mod.refresh_body(raw, HEAD, CHECKS)
            self.assertEqual((exp in out, hn in out, out.count("Head commit:")), (True, True, cnt))
            self.assertTrue(self.mod.check_evidence({"headRefOid": HEAD, "body": out}, CHECKS)[0])

    def test_cli_check_update_read_gh_and_errors(self):
        ok_p = (0, json.dumps({"headRefOid": HEAD, "body": body_of()}), "")
        st_p = (0, ok_p[1].replace(f"`{HEAD}`", f"`{OLD}`"), "")
        ok_chk, calls, pr_r, chk_r = (0, json.dumps(CHECKS), ""), [], ok_p, ok_p

        def fake_run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess:
            calls.append((cmd, kw.get("input")))
            res: dict[tuple[str, ...], tuple[int, str, str]] = {("gh", "pr", "view", "10"): pr_r}
            res[("gh", "pr", "checks", "10")], res[("gh", "pr", "edit", "10")] = chk_r, (0, "", "")
            self.assertIn(tuple(cmd[:4]), res)
            return subprocess.CompletedProcess(cmd, *res[tuple(cmd[:4])])

        def run_cli(argv: list[str]) -> tuple[int, str, str]:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                return self.mod.main(argv), out.getvalue(), err.getvalue()

        chk_j = json.dumps([chk("harness-checks", f"{RB}/9999/job/1")])
        cases = [
            (ok_p, ok_chk, ["check", "10"], 0, f"PASS: verified head {HEAD[:7]}", ""),
            (st_p, ok_chk, ["check", "10"], 1, f"FAIL: Head commit line names {OLD}", ""),
            (st_p, ok_chk, ["update", "10"], 0, f"Head commit: `{HEAD}`", ""),
            (st_p, ok_chk, ["update", "10", "--apply"], 0, "", ""),
            (ok_p, (1, "", "no checks reported"), ["check", "10"], 0, "PASS:", ""),
            (ok_p, (8, chk_j, "fail"), ["check", "10"], 1, "9999", ""),
            (ok_p, (1, "", "auth err"), ["check", "10"], 1, "", "gh pr checks failed"),
            (ok_p, (0, '["bad"]', ""), ["update", "10"], 1, "", "list of objects"),
        ]
        for raw, err_s in (("[]", "JSON"), ("null", "JSON"), ("{", "failed")):
            cases.append(((0, raw, ""), ok_chk, ["update", "10"], 1, "", err_s))
        with mock.patch.object(subprocess, "run", side_effect=fake_run):
            for pr_r, chk_r, argv, want_c, want_o, want_e in cases:
                code, out, err = run_cli(argv)
                self.assertEqual((code, want_o in out, want_e in err), (want_c, True, True), err)
            edits = [inp for c, inp in calls if tuple(c[:4]) == ("gh", "pr", "edit", "10")]
            self.assertEqual((len(edits), HEAD in edits[0]), (1, True))
        with mock.patch.object(subprocess, "run", side_effect=OSError("gh missing")):
            code, _, err = run_cli(["check", "10"])
            self.assertEqual((code, "gh missing" in err), (1, True))
        cmd = [sys.executable, str(SCRIPT_PATH), "check", "0"]
        proc = subprocess.run(cmd, capture_output=True, check=False)  # nosec B603
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
