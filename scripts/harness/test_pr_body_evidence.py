import contextlib
import importlib.util
import io
import json
import subprocess  # nosec B404
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().with_name("pr-body-evidence.py")
HEAD, OLD = "ab12" * 10, "cd34" * 10
RUN_BASE = "https://github.com/kangourouuu/feliroo/actions/runs"
RUN_HC, RUN_CE = f"{RUN_BASE}/52314287394/job/1", f"{RUN_BASE}/52314287400/job/2"


def load_module():
    spec = importlib.util.spec_from_file_location("pr_body_evidence", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def body_of(head_line: str = f"Head commit: `{HEAD}`", proof: str | None = None) -> str:
    sec = f"    $ pytest -q\n\n- harness-checks: {RUN_HC}\n- code-evidence: {RUN_CE}"
    return f"## What\n\nX.\n\n## Proof it works\n\n{head_line}\n\n{proof or sec}\n\n## End\n"


def chk(name: str, link: str, bucket: str = "pass") -> dict:
    return {"name": name, "bucket": bucket, "link": link}


def make_checks() -> list[dict]:
    return [chk("harness-checks", RUN_HC), chk("code-evidence", RUN_CE), chk("merge-gates", "")]


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.mod = load_module()

    def test_accepts_head_commit_forms_and_proof_variants(self):
        checks = make_checks()
        labels = [f"{p} `{HEAD}`" for p in ("Head commit:", "- Head commit:", "- **Head commit:**")]
        proofs = (
            "```sh\npython3 -m unittest\n```\n52314287394\n52314287400",
            "### Run\n\n    pytest\n\n52314287394 52314287400",
        )
        for lbl, prf in [(a, b) for a in labels for b in proofs]:
            ok, m = self.mod.check_evidence({"headRefOid": HEAD, "body": body_of(lbl, prf)}, checks)
            self.assertTrue(ok, m)

    def test_rejects_bad_head_proof_runs_and_malformed_inputs(self):
        checks, runs = make_checks(), "52314287394\n52314287400\n"
        bad = [
            (body_of(""), "Head commit"),
            (body_of(f"Head commit: `{OLD}`"), OLD),
            (body_of(f"Head commit: {HEAD}"), "backtick"),
            (body_of("Head commit: `ab12ab1`"), "backtick"),
            (body_of(f"```\nHead commit: `{HEAD}`\n```"), "Head commit"),
            (body_of(f"<!-- Head commit: `{HEAD}` -->"), "Head commit"),
            (body_of(f"Head commit: `{HEAD}`\nHead commit: `{OLD}`"), OLD),
            (f"Head commit: `{HEAD}`\n\n## How it works\n\npytest\n\n{runs}", "Proof it works"),
            (f"```\n## Proof it works\npytest\n```\nHead commit: `{HEAD}`\n{runs}", "Proof"),
            (f"## What\npython3\n## Proof it works\nHead commit: `{HEAD}`\n# N\n{runs}", "Proof"),
            (body_of(f"<!-- note --> Head commit: `{OLD}`"), OLD),
            (body_of(f"<!-- m\n--> Head commit: `{OLD}`"), OLD),
            (body_of(f"<!-- a --> <!-- b\nHead commit: `{OLD}`\n-->"), "missing Head commit"),
        ]
        b0, body = body_of(), body_of(proof="pytest\n\n52314287394")
        bad += [(body + s, "52314287400") for s in ("\n<!-- 52314287400 -->", "\n9523142874001")]
        bad_in = [({"headRefOid": HEAD, "body": b}, checks, exp) for b, exp in bad]
        bad_in += [
            ("x", checks, "JSON"),
            ({"body": None}, checks, "PR body"),
            ({"body": b0}, checks, "PR headRefOid"),
            ({"body": b0, "headRefOid": 123}, checks, "PR headRefOid"),
            ({"headRefOid": "s", "body": b0}, checks, "40-character"),
            ({"headRefOid": HEAD, "body": b0}, "bad", "list of"),
            ({"headRefOid": HEAD, "body": b0}, ["bad"], "list of"),
        ]
        for pr, row, exp in bad_in:
            ok, d = self.mod.check_evidence(pr, row)
            self.assertEqual((ok, exp in d), (False, True), d)
        older = chk("harness-checks", f"{RUN_BASE}/111/job/1", "fail")
        sub = [older, make_checks()[0], chk("code-evidence", "https://ex.com/s")]
        res = self.mod.check_evidence({"headRefOid": HEAD, "body": body}, checks)
        sub_ok = self.mod.check_evidence({"headRefOid": HEAD, "body": body}, sub)[0]
        self.assertEqual((sub_ok, res[0], "52314287400" in res[1]), (True, False, True))

    def test_refresh_body_preserves_trailing_text_comments_and_fences(self):
        ho, hn, checks = f"Head commit: `{OLD}`", f"Head commit: `{HEAD}`", make_checks()
        body = (
            f"- **Head commit:** `{OLD}`\n\nPublic GitHub Actions runs on `{OLD}`:\n\n"
            f"## Proof it works\n\n    $ python3 -m unittest\n\n- harness-checks: {RUN_HC}\n\n"
            "## Test coverage\n\nKeep me.\n"
        )
        once = self.mod.refresh_body(body, HEAD, checks)
        wants = (f"- **Head commit:** `{HEAD}`", f"on `{HEAD}`:", "52314287400", "Keep me.")
        self.assertEqual(once, self.mod.refresh_body(once, HEAD, checks))
        ok_once = self.mod.check_evidence({"headRefOid": HEAD, "body": once}, checks)[0]
        self.assertTrue(ok_once and once.count("52314287394") == 1)
        self.assertTrue(all(w in once for w in wants))
        added = self.mod.refresh_body("## What changes\n\nText.\n", HEAD, checks)
        self.assertTrue(all(w in added for w in (hn, "## Proof it works", "52314287394")))
        self.assertEqual(self.mod.refresh_body(added, HEAD, checks), added)
        self.assertRaises(TypeError, self.mod.refresh_body, None, HEAD, checks)
        self.assertRaises(ValueError, self.mod.refresh_body, "x", "short", checks)
        tail = body_of(f"{ho} (verified with `python3 -m unittest`)", "52314287394 52314287400")
        self.assertTrue(self.mod.check_evidence({"headRefOid": OLD, "body": tail}, checks)[0])
        open_c = f"{ho} <!-- note\nhidden `{OLD}`\n-->"
        cases = [
            (tail, f"{hn} (verified with `python3 -m unittest`)", 1),
            (body_of(open_c), open_c.replace(OLD, HEAD, 1), 1),
            (body_of("Head commit: <!-- note\n-->"), f"{hn} <!-- note", 1),
            (body_of(f"<!-- note --> {ho}"), f"<!-- note --> {hn}", 1),
            (body_of(f"<!-- m\n--> {ho}"), f"<!-- m\n--> {hn}", 1),
            (body_of(f"<!-- a --> <!-- b\n{ho}\n-->"), f"<!-- a --> <!-- b\n{ho}\n-->", 2),
            (f"```\n{ho}\n```\n~~~\n## Proof it works\n~~~\n", f"```\n{ho}\n```", 2),
        ]
        for raw, exp, cnt in cases:
            out = self.mod.refresh_body(raw, HEAD, checks)
            self.assertEqual((exp in out, hn in out, out.count("Head commit:")), (True, True, cnt))
            self.assertTrue(self.mod.check_evidence({"headRefOid": HEAD, "body": out}, checks)[0])

    def test_cli_check_update_read_gh_and_errors(self):
        pr = json.dumps({"headRefOid": HEAD, "body": body_of()})
        stale = json.dumps({"headRefOid": HEAD, "body": body_of(f"Head commit: `{OLD}`")})
        ok_c, calls = json.dumps(make_checks()), []
        pr_r, chk_r = (0, pr, ""), (0, ok_c, "")

        def fake_run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess:
            calls.append((cmd, kw.get("input")))
            r = pr_r if cmd[2] == "view" else chk_r if cmd[2] == "checks" else (0, "", "")
            return subprocess.CompletedProcess(cmd, *r)

        def run_cli(argv: list[str]) -> tuple[int, str, str]:
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                return self.mod.main(argv), out.getvalue(), err.getvalue()

        ok_p, st_p, ok_c = (0, pr, ""), (0, stale, ""), (0, ok_c, "")
        chk_j = json.dumps([chk("harness-checks", f"{RUN_BASE}/9999/job/1")])
        cases = [
            (ok_p, ok_c, ["check", "10"], 0, f"PASS: verified head {HEAD[:7]}", ""),
            (st_p, ok_c, ["check", "10"], 1, f"FAIL: Head commit line names {OLD}", ""),
            (st_p, ok_c, ["update", "10"], 0, f"Head commit: `{HEAD}`", ""),
            (st_p, ok_c, ["update", "10", "--apply"], 0, "", ""),
            (ok_p, (1, "", "no checks reported"), ["check", "10"], 0, "PASS:", ""),
            (ok_p, (8, chk_j, "fail"), ["check", "10"], 1, "9999", ""),
            (ok_p, (1, "", "auth err"), ["check", "10"], 1, "", "gh pr checks failed"),
            (ok_p, (0, '["bad"]', ""), ["update", "10"], 1, "", "list of objects"),
            ((0, "[]", ""), ok_c, ["update", "10"], 1, "", "JSON object"),
            ((0, "null", ""), ok_c, ["update", "10"], 1, "", "JSON object"),
            ((0, "{", ""), ok_c, ["update", "10"], 1, "", "pr-body-evidence failed"),
        ]
        with mock.patch.object(subprocess, "run", side_effect=fake_run):
            for pr_r, chk_r, argv, want_c, want_o, want_e in cases:
                code, out, err = run_cli(argv)
                self.assertEqual((code, want_o in out, want_e in err), (want_c, True, True), err)
            edits = [(c, inp) for c, inp in calls if c[:3] == ["gh", "pr", "edit"]]
            self.assertEqual((len(edits), HEAD in edits[0][1]), (1, True))
        with mock.patch.object(subprocess, "run", side_effect=OSError("gh missing")):
            code, _, err = run_cli(["check", "10"])
            self.assertEqual((code, "gh missing" in err), (1, True))
        proc = subprocess.run(  # nosec B603
            [sys.executable, str(SCRIPT_PATH), "check", "0"], capture_output=True, check=False
        )
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
