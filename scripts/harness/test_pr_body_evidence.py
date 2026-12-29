import contextlib
import importlib.util
import io
import json
import subprocess  # nosec B404
import sys
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
SCRIPT_PATH = HARNESS_DIR / "pr-body-evidence.py"
HEAD, OLD = "ab12" * 10, "cd34" * 10
RUN_BASE = "https://github.com/kangourouuu/feliroo/actions/runs"
RUN_HC, RUN_CE = f"{RUN_BASE}/52314287394/job/1", f"{RUN_BASE}/52314287400/job/2"


def load_module():
    spec = importlib.util.spec_from_file_location("pr_body_evidence", SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise FileNotFoundError(SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
            "### Run\n\n    pytest\n\nRuns 52314287394 and 52314287400",
        )
        for label in labels:
            for proof in proofs:
                ok, detail = self.mod.check_evidence(
                    {"headRefOid": HEAD, "body": body_of(label, proof)}, checks
                )
                self.assertTrue(ok, detail)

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
        ]
        for body, expected in bad:
            ok, detail = self.mod.check_evidence({"headRefOid": HEAD, "body": body}, checks)
            self.assertFalse(ok)
            self.assertIn(expected, detail)
        older = chk("harness-checks", f"{RUN_BASE}/111/job/1", "fail")
        no_link = chk("code-evidence", "https://example.com/status")
        body = body_of(proof="pytest\n\n52314287394")
        subset = [older, chk("harness-checks", RUN_HC), no_link]
        self.assertTrue(self.mod.check_evidence({"headRefOid": HEAD, "body": body}, subset)[0])
        res = self.mod.check_evidence({"headRefOid": HEAD, "body": body}, checks)
        self.assertFalse(res[0])
        self.assertIn("52314287400", res[1])
        for suffix in ("\n<!-- 52314287400 -->", "\n9523142874001"):
            out = self.mod.check_evidence({"headRefOid": HEAD, "body": body + suffix}, checks)
            self.assertFalse(out[0])
        bad_in = [("x", []), ({"body": None}, []), ({"headRefOid": "s", "body": body_of()}, [])]
        bad_in += [({"headRefOid": HEAD, "body": body_of()}, c) for c in ("bad", ["bad"])]
        for pr, row in bad_in:
            self.assertFalse(self.mod.check_evidence(pr, row)[0])

    def test_refresh_body_updates_idempotently_and_adds_missing_sections(self):
        body = (
            f"- **Head commit:** `{OLD}`\n\nPublic GitHub Actions runs on `{OLD}`:\n\n"
            f"## Proof it works\n\n    $ python3 -m unittest\n\n- harness-checks: {RUN_HC}\n\n"
            "## Test coverage\n\nKeep me.\n"
        )
        checks = make_checks()
        once = self.mod.refresh_body(body, HEAD, checks)
        self.assertEqual(once, self.mod.refresh_body(once, HEAD, checks))
        for want in (f"- **Head commit:** `{HEAD}`", f"on `{HEAD}`:", "52314287400", "Keep me."):
            self.assertIn(want, once)
        self.assertEqual(once.count("52314287394"), 1)
        self.assertTrue(self.mod.check_evidence({"headRefOid": HEAD, "body": once}, checks)[0])
        added = self.mod.refresh_body("## What changes\n\nText.\n", HEAD, checks)
        for want in (f"Head commit: `{HEAD}`", "## Proof it works", "52314287394", "52314287400"):
            self.assertIn(want, added)
        self.assertEqual(self.mod.refresh_body(added, HEAD, checks), added)
        with self.assertRaises(TypeError):
            self.mod.refresh_body(None, HEAD, checks)
        with self.assertRaises(ValueError):
            self.mod.refresh_body("x", "short", checks)

    def test_cli_check_update_and_errors(self):
        pr = {"headRefOid": HEAD, "body": body_of()}
        stale = {"headRefOid": HEAD, "body": body_of(f"Head commit: `{OLD}`")}
        calls, mode = [], "ok"

        def fake_run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess:
            calls.append((cmd, kw.get("input")))
            if cmd[1:3] == ["pr", "view"]:
                out = json.dumps(stale if mode == "stale" else pr)
                return subprocess.CompletedProcess(cmd, 0, out, "")
            if cmd[1:3] == ["pr", "checks"]:
                return subprocess.CompletedProcess(cmd, 0, json.dumps(make_checks()), "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        out, patch_run = io.StringIO(), mock.patch.object(subprocess, "run", side_effect=fake_run)
        with patch_run, contextlib.redirect_stdout(out):
            self.assertEqual(self.mod.main(["check", "10"]), 0)
            mode = "stale"
            self.assertEqual(self.mod.main(["check", "10"]), 1)
            self.assertEqual(self.mod.main(["update", "10"]), 0)
            self.assertNotIn(["gh", "pr", "edit"], [c[0][:3] for c in calls])
            self.assertEqual(self.mod.main(["update", "10", "--apply"]), 0)
        edits = [(c, inp) for c, inp in calls if c[:3] == ["gh", "pr", "edit"]]
        self.assertEqual((len(edits), HEAD in edits[0][1]), (1, True))
        err = io.StringIO()
        patch_bad = mock.patch.object(subprocess, "run", side_effect=OSError("gh missing"))
        with patch_bad, contextlib.redirect_stderr(err):
            self.assertEqual(self.mod.main(["check", "10"]), 1)
        self.assertIn("gh missing", err.getvalue())
        proc = subprocess.run(  # nosec B603
            [sys.executable, str(SCRIPT_PATH), "check", "0"], capture_output=True, check=False
        )
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
