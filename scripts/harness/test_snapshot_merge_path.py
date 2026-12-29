import contextlib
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
HEAD, OLD = "ab12" * 10, "cd34" * 10
OPUS, NEON = "Reviewer: claude-opus-5-6", "Reviewer: gemini-4-neon"
FALLBACK = "Fallback: Claude has no allowance"
SNAP = "data/snapshots"
SNAP_FILES = [{"path": f"{SNAP}/s{i}.md"} for i in range(100)]
ONE_SNAP = [{"path": f"{SNAP}/status.json"}]


def fx(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def load_snapshot_facts() -> dict:
    return {
        "pr": json.loads(fx("pr-view.json")) | {"files": ONE_SNAP},
        "checks": json.loads(fx("pr-checks.json")),
        "run_log": [json.loads(ln) for ln in fx("run-log.jsonl").splitlines()],
        "reviews": json.loads(fx("reviews.json")),
        "template": TEMPLATE.read_text(encoding="utf-8"),
        "evaluation": {"head": HEAD, "static": "pass"},
    }


class SnapshotDetectionTests(unittest.TestCase):
    def setUp(self):
        self.snaps = runpy.run_path(str(HARNESS_DIR / "merge-gate-snapshots.py"))

    def test_snapshot_path_validation_rejects_traversal_dots_and_empty_segments(self):
        good = (f"{SNAP}/status.json", f"{SNAP}/a/b.md")
        self.assertEqual([p for p in good if not self.snaps["is_snapshot_path"](p)], [])
        sfx = ("", "/", "/.", "/..", "//a.md", "/./a.md", "/a.md/", "/../sources.yaml")
        extra = (f"./{SNAP}/a.md", f"{SNAP}-old/a.md", "DATA/snapshots/a.md", f"other/{SNAP}/a.md")
        bad = [f"{SNAP}{s}" for s in sfx] + list(extra)
        self.assertEqual([p for p in bad if self.snaps["is_snapshot_path"](p)], [])

    def test_is_snapshot_only_pr_and_approval_notes(self):
        fn, notes = self.snaps["is_snapshot_only_pr"], self.snaps["snapshot_approval_notes"]
        sf = [{"path": f"{SNAP}/a.md"}]
        self.assertTrue(fn({"files": sf, "changedFiles": 1}) and notes({"files": sf}))
        self.assertTrue(fn({"files": sf, "previousPaths": [f"{SNAP}/b.md"]}))
        bad_k = ({"changedFiles": 2}, {"previousPaths": "bad"}, {"previousPaths": [1]})
        bad_k2 = ({"previousPaths": ["docs/x"]}, {"files": sf + [{"path": "docs/a.md"}]})
        bad = [{"files": x} for x in ([], "bad", [{"path": 1}])]
        for pr in bad + [{"files": sf, **k} for k in bad_k + bad_k2]:
            self.assertFalse(fn(pr) or notes(pr), pr)


class SnapshotMergePathTests(unittest.TestCase):
    def setUp(self):
        self.gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))
        self.base_pr = load_snapshot_facts()["pr"]

    def eval(self, **overrides: object) -> dict:
        return self.gates["evaluate_gates"](load_snapshot_facts() | overrides)

    def test_snapshot_pr_requires_owner_approval_on_latest_head(self):
        no_rev = self.eval(reviews=[])
        self.assertFalse(no_rev["user approval"][0] or "snapshot" not in no_rev["user approval"][1])
        old = [{"user": {"login": "kangourouuu"}, "state": "APPROVED", "commit_id": OLD}]
        ok = self.eval()
        self.assertFalse(self.eval(reviews=old)["user approval"][0])
        self.assertTrue(ok["user approval"][0] and "snapshot" in ok["user approval"][1])

    def test_snapshot_verdict_formats_for_opus_and_gemini_fallback(self):
        cases = (
            (f"PASS\n{OPUS}\n\nReviewed commit: {HEAD}", True),
            (f"PASS\n{NEON}\n{FALLBACK}\n\nReviewed commit: {HEAD}", True),
            (f"PASS\n{NEON}\n\nReviewed commit: {HEAD}", False),
            (f"PASS\n{OPUS}\n\nReviewed commit: {OLD}", False),
        )
        for body, expected in cases:
            pr = self.base_pr | {"comments": [{"authorAssociation": "OWNER", "body": body}]}
            self.assertEqual(self.eval(pr=pr)["review verdict"][0], expected, body)

    def test_snapshot_evaluation_gate_and_required_checks(self):
        ev_short = {"head": "short", "static": "pass"}
        bads = (None, [], "pass", ev_short, {"head": OLD, "static": "pass"})
        for ev in bads + ({"head": HEAD, "static": "fail"}, {"head": HEAD}):
            self.assertFalse(self.eval(evaluation=ev)["evaluation"][0])
        pr_s = self.base_pr | {"headRefOid": "short"}
        self.assertIn("40-character", self.eval(pr=pr_s, evaluation=ev_short)["evaluation"][1])
        self.assertTrue(self.eval()["evaluation"][0] and "Step 3" in self.eval()["evaluation"][1])
        for files in ([{"path": "docs/a.md"}], []):
            pr_n = self.base_pr | {"files": files, "changedFiles": len(files)}
            ok_n, msg_n = self.eval(pr=pr_n, evaluation=None)["evaluation"]
            self.assertTrue(ok_n and "not a snapshot-only PR" in msg_n)
        self.assertFalse(self.eval(checks=[])["checks"][0])

    def test_incomplete_file_list_fails_gate_11_and_forces_gate_7_approval(self):
        for files, total, count in ((SNAP_FILES, 101, "100 of 101"), (ONE_SNAP, 2, "1 of 2")):
            pr = self.base_pr | {"files": files, "changedFiles": total}
            for ev in (None, {"head": HEAD, "static": "fail"}, {"head": HEAD, "static": "pass"}):
                res = self.eval(pr=pr, evaluation=ev)
                ok_ev, msg_ev = res["evaluation"]
                self.assertTrue(not ok_ev and count in msg_ev and "snapshot-only" in msg_ev)
                self.assertTrue(res["user approval"][0] and count in res["user approval"][1])
                no_r = self.eval(pr=pr, evaluation=ev, reviews=[])["user approval"]
                self.assertTrue(not no_r[0] and count in no_r[1])
        for bad_pr in ({"files": "bad"}, {}):
            ok_bad, msg_bad = self.gates["snapshot_gates"]["check_evaluation"](bad_pr, None)
            self.assertFalse(ok_bad or "snapshot-only" not in msg_bad)


class SnapshotCliAndCleanupTests(unittest.TestCase):
    def setUp(self):
        self.gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run_log = self.root / "r.jsonl"
        self.eval_file = self.root / ".agent-runs/evaluation.json"
        self.run_log.write_text(fx("run-log.jsonl"), encoding="utf-8")
        self.eval_file.parent.mkdir(parents=True)
        self.pr, self.reviews = load_snapshot_facts()["pr"], json.loads(fx("reviews.json"))

    def fake_run(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess:
        if tuple(cmd[:2]) == ("git", "merge-tree"):
            return subprocess.CompletedProcess(cmd, 0, "tree\n", "")
        replies = {
            ("gh", "pr", "view"): json.dumps(self.pr),
            ("gh", "pr", "checks"): fx("pr-checks.json"),
            ("gh", "api", "repos/kangourouuu/feliroo/pulls/10/reviews"): json.dumps(self.reviews),
            ("gh", "api", "repos/{owner}/{repo}/pulls/10/files"): "",
            ("gh", "api", "repos/{owner}/{repo}/pulls/10/files?per_page=100"): "b1 x\n",
            ("gh", "api", "repos/{owner}/{repo}/git/blobs/b1"): "e30K\n",
        }
        if len(cmd) < 3 or (key := (cmd[0], cmd[1], cmd[2])) not in replies:
            raise AssertionError(f"unexpected command: {cmd}")
        return subprocess.CompletedProcess(cmd, 0, replies[key], "")

    def run_cli(self) -> tuple[int, str]:
        out = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=self.fake_run),
            mock.patch.dict(self.gates["main"].__globals__, {"REPO_ROOT": self.root}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            return self.gates["main"](["10"], run_log=self.run_log), out.getvalue()

    def test_cli_reads_evaluation_json_and_fails_closed_on_missing_or_malformed(self):
        target = self.root / "real.json"
        target.write_text(json.dumps({"head": HEAD, "static": "pass"}), encoding="utf-8")
        for bad in (None, b"{broken", b"\xff\xfe", target):
            self.eval_file.unlink(missing_ok=True)
            if isinstance(bad, Path):
                self.eval_file.symlink_to(bad)
            elif bad is not None:
                self.eval_file.write_bytes(bad)
            code, out = self.run_cli()
            self.assertEqual((code, bad is not None or "FAIL 11. evaluation" in out), (1, True))
        self.eval_file.unlink()
        self.eval_file.write_bytes(target.read_bytes())
        c_ok, o_ok = self.run_cli()
        self.assertEqual((c_ok, "PASS 11. evaluation:" in o_ok), (0, True))
        self.eval_file.write_bytes(b"{broken")
        self.pr["files"] = [{"path": "docs/a.md"}]
        c_non, o_non = self.run_cli()
        self.assertEqual((c_non, "not a snapshot-only PR" in o_non), (0, True))

    def test_cli_fails_closed_on_truncated_snapshot_file_list(self):
        for files, total, count in ((SNAP_FILES, 101, "100 of 101"), (ONE_SNAP, 2, "1 of 2")):
            self.pr |= {"files": files, "changedFiles": total}
            for ev in (None, json.dumps({"head": HEAD, "static": "fail"})):
                self.eval_file.unlink(missing_ok=True)
                if ev is not None:
                    self.eval_file.write_text(ev, encoding="utf-8")
                code, out = self.run_cli()
                self.assertEqual((code, "FAIL 11. evaluation:" in out and count in out), (1, True))
            self.reviews = []
            code_rev, out_rev = self.run_cli()
            self.assertEqual((code_rev, "FAIL 7." in out_rev and count in out_rev), (1, True))
            self.reviews = json.loads(fx("reviews.json"))

    def test_merge_pr_runs_branch_cleanup_for_snapshot_branch(self):
        merge_pr = runpy.run_path(str(HARNESS_DIR / "merge-pr.py"))
        test_mod = runpy.run_path(str(HARNESS_DIR / "test_merge_pr.py"))
        br = "chore/snapshots-version-day"
        calls, runner = test_mod["make_runner"]([(self.root, "develop")], head_branch=br)
        with contextlib.redirect_stdout(io.StringIO()):
            code = merge_pr["main"](["12"], runner=runner, cwd=self.root)
        self.assertEqual((code, test_mod["cleanup_flags"](calls)), (0, [False, True]))


if __name__ == "__main__":
    unittest.main()
