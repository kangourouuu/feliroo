import contextlib
import io
import json
import runpy
import tempfile
import unittest
from pathlib import Path

D = Path(__file__).resolve().parent
MPR, MOD = (runpy.run_path(str(D / n)) for n in ("test_merge_pr.py", "merge-gate-checks.py"))
MERGE, MR = runpy.run_path(str(D / "merge-pr.py"))["main"], MPR["make_runner"]
REPO, U = "kangourouuu/feliroo", MPR["RUN_URL"]
MG, HC, CE, ERR = "merge-gates", "harness-checks", "code-evidence", MOD["MergeError"]
F, P, S = "fail", "pending", "pass"


def row(n, b, s="F", r="", lk=""):
    return {"name": n, "bucket": b, "state": s, "link": lk or (f"{U}/{r}/job/1" if r else "")}


def cj(*items):
    return json.dumps([row(*i) for i in items])


class MergeGateChecksTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cwd, self.sleeps = Path(t.name), []

    def merge_out(self, **opts):
        mc, mr = MR([(self.cwd, "develop")], **opts)
        with contextlib.redirect_stdout(out := io.StringIO()), contextlib.redirect_stderr(out):
            c = MERGE(["12"], runner=mr, cwd=self.cwd, sleep=lambda _: None)
        return c, out.getvalue(), mc

    def test_wait_for_merge_gates_polling_rerun_and_errors(self):
        wait = MOD["wait_for_merge_gates"]
        c1, r1 = MR([], checks_seq=[(0, cj((MG, F, "F", "100"), (MG, S, "S", "200")), "")])
        wait(12, r1, self.cwd, sleep=self.sleeps.append, attempt_limit=3)
        self.assertEqual(c1, [["gh", "pr", "checks", "12", "--json", "name,bucket,state,link"]])
        first = cj((MG, F, "F", "100"), (MG, F, "F", "200"), (CE, F, "F", "198"))
        seq = [(1, first, ""), (8, cj((MG, P, "P", "200")), ""), (0, cj((MG, S, "S", "200")), "")]
        c2, r2 = MR([], checks_seq=seq)
        wait(12, r2, self.cwd, sleep=self.sleeps.append, attempt_limit=4, poll_interval=5.0)
        self.assertEqual(self.sleeps, [5.0, 5.0])
        want = [["gh", "run", "rerun", "200", "--repo", REPO, "--failed"]]
        self.assertEqual([c for c in c2 if c[:3] == ["gh", "run", "rerun"]], want)
        self.assertFalse(any({"--admin", "--no-verify", "--force", "-f"} & set(c) for c in c2))
        bad = ("", "https://example.com/status", f"{U}/20abc/job/1")
        for replies, msg, reruns in [
            ([(0, cj((HC, S, "S", "1")), "")], MG, 0),
            ([(1, cj((MG, F, "FAILURE", "555")), "")] * 2, "555", 1),
            ([(8, cj((MG, P, "IN_PROGRESS", "777")), "")] * 2, "attempt limit", 0),
            *[([(1, cj((MG, F, "F", "", u)), "")], "numeric", 0) for u in bad],
        ]:
            c, r = MR([], checks_seq=replies)
            with self.assertRaisesRegex(ERR, msg):
                wait(12, r, self.cwd, sleep=self.sleeps.append, attempt_limit=2)
            self.assertEqual(len([x for x in c if x[:3] == ["gh", "run", "rerun"]]), reruns)

    def test_update_develop_verifies_branch_before_fast_forward(self):
        update = MOD["update_local_develop"]
        calls, runner = MR([(self.cwd, "develop")])
        update(runner, self.cwd)
        self.assertIn(["git", "merge", "--ff-only", "origin/develop"], calls)
        c = [("develop", {"fetch_code": 1}, "fetch"), ("develop", {"ff_code": 1}, "ff-only")]
        for branch, kw, msg in [*c, ("main", {}, "develop"), ("", {}, "detached HEAD")]:
            bc, br = MR([(self.cwd, branch)], **kw)
            with self.assertRaisesRegex(ERR, msg):
                update(br, self.cwd)
            if branch != "develop":
                self.assertNotIn(["git", "merge", "--ff-only", "origin/develop"], bc)

    def test_initial_gates_and_merge_pr_integration(self):
        g5 = "FAIL 5. checks: not green: [{'name': 'code-evidence'}, {'name': 'merge-gates'}]\n"
        for name, b in ((CE, F), (CE, P), (HC, F)):
            rows = [row(HC, S, "S", "1"), row(name, b, "F", "2"), row(MG, F, "F", "9")]
            _, r = MR([], gate_code=1, gate_first_stdout=g5, checks_seq=[(1, json.dumps(rows), "")])
            with self.assertRaisesRegex(ERR, name):
                MOD["run_initial_gates"](r, ["py", "check-merge-gates.py", "12"], self.cwd)
            c, _, mc = self.merge_out(gate_codes=[1], gate_first_stdout=g5, checks_seq=[rows])
            self.assertTrue(c != 0 and not [x for x in mc if x[:3] == ["gh", "run", "rerun"]])
        ok_seq = [[row(HC, S, "S", "1"), row(CE, S, "S", "2"), row(MG, F, "F", "99")]]
        seq = ok_seq + [[row(MG, F, "F", "99")], [row(MG, S, "S", "99")]]
        opts = {"gate_codes": [1, 0], "gate_first_stdout": "FAIL 5. checks: merge-gates\n"}
        for args, ok in ((opts | {"checks_seq": seq}, True), ({"ff_code": 1}, False)):
            c, out, mc = self.merge_out(**args)
            self.assertEqual(c == 0, ok, out)
            self.assertIn("already merged" if not ok else "PASS", out)
            self.assertEqual(ok, ["gh", "run", "rerun", "99", "--repo", REPO, "--failed"] in mc)


if __name__ == "__main__":
    unittest.main()
