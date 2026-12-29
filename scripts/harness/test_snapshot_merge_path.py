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


def load_snapshot_facts() -> dict:
    pr = json.loads((FIXTURES / "pr-view.json").read_text(encoding="utf-8"))
    pr["files"] = [{"path": "data/snapshots/status.json"}]
    return {
        "pr": pr,
        "checks": json.loads((FIXTURES / "pr-checks.json").read_text(encoding="utf-8")),
        "run_log": [json.loads(ln) for ln in (FIXTURES / "run-log.jsonl").read_text().splitlines()],
        "reviews": json.loads((FIXTURES / "reviews.json").read_text(encoding="utf-8")),
        "template": TEMPLATE.read_text(encoding="utf-8"),
        "evaluation": {"head": HEAD, "static": "pass"},
    }


class SnapshotDetectionTests(unittest.TestCase):
    def setUp(self):
        self.snaps = runpy.run_path(str(HARNESS_DIR / "merge-gate-snapshots.py"))

    def test_snapshot_path_validation_rejects_traversal_dots_and_empty_segments(self):
        for path in ("data/snapshots/status.json", "data/snapshots/a/b.md"):
            self.assertTrue(self.snaps["is_snapshot_path"](path), path)
        pfx = "data/snapshots"
        bad = [
            pfx,
            f"{pfx}/",
            f"{pfx}/.",
            f"{pfx}/..",
            f"{pfx}//a.md",
            f"{pfx}/./a.md",
            f"./{pfx}/a.md",
            f"{pfx}/a.md/",
            f"{pfx}/../sources.yaml",
            "data/snapshots-old/a.md",
            "DATA/snapshots/a.md",
            "other/data/snapshots/a.md",
        ]
        for path in bad:
            self.assertFalse(self.snaps["is_snapshot_path"](path), path)

    def test_is_snapshot_only_pr_and_approval_notes(self):
        fn, notes = self.snaps["is_snapshot_only_pr"], self.snaps["snapshot_approval_notes"]
        snap_pr = {"files": [{"path": "data/snapshots/a.md"}], "changedFiles": 1}
        self.assertTrue(fn(snap_pr) and notes(snap_pr))
        renamed = {"files": [{"path": "data/snapshots/b.md"}]}
        self.assertTrue(fn(renamed | {"previousPaths": ["data/snapshots/a.md"]}))
        snap_f = [{"path": "data/snapshots/a.md"}]
        non_snap = [
            {"files": []},
            {"files": "bad"},
            {"files": [{"path": 1}]},
            {"files": snap_f, "changedFiles": 2},
            {"files": snap_f, "previousPaths": "bad"},
            {"files": snap_f, "previousPaths": [1]},
            {"files": snap_f, "previousPaths": ["docs/old.md"]},
            {"files": snap_f + [{"path": "docs/a.md"}]},
        ]
        for pr in non_snap:
            self.assertFalse(fn(pr), pr)
            self.assertEqual(notes(pr), [])


class SnapshotMergePathTests(unittest.TestCase):
    def setUp(self):
        self.gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))

    def test_snapshot_pr_requires_owner_approval_on_latest_head(self):
        no_review = self.gates["evaluate_gates"](load_snapshot_facts() | {"reviews": []})
        self.assertFalse(no_review["user approval"][0])
        self.assertIn("snapshot", no_review["user approval"][1])
        old_review = [{"user": {"login": "kangourouuu"}, "state": "APPROVED", "commit_id": OLD}]
        stale = self.gates["evaluate_gates"](load_snapshot_facts() | {"reviews": old_review})
        self.assertFalse(stale["user approval"][0])
        ok = self.gates["evaluate_gates"](load_snapshot_facts())
        self.assertTrue(ok["user approval"][0])
        self.assertIn("snapshot", ok["user approval"][1])

    def test_snapshot_verdict_formats_for_opus_and_gemini_fallback(self):
        cases = [
            (f"PASS\n{OPUS}\n\nReviewed commit: {HEAD}", True),
            (f"PASS\n{NEON}\n{FALLBACK}\n\nReviewed commit: {HEAD}", True),
            (f"PASS\n{NEON}\n\nReviewed commit: {HEAD}", False),
            (f"PASS\n{OPUS}\n\nReviewed commit: {OLD}", False),
        ]
        for body, expected in cases:
            with self.subTest(body=body):
                facts = load_snapshot_facts()
                facts["pr"]["comments"] = [
                    {"authorAssociation": "OWNER", "body": body, "createdAt": "2026-12-28"}
                ]
                res = self.gates["evaluate_gates"](facts)["review verdict"]
                self.assertEqual(res[0], expected, res)

    def test_snapshot_evaluation_gate_and_required_checks(self):
        ev_short = {"head": "short", "static": "pass"}
        ev_old = {"head": OLD, "static": "pass"}
        ev_fail = {"head": HEAD, "static": "fail"}
        for ev in (None, [], "pass", ev_short, ev_old, ev_fail, {"head": HEAD}):
            res = self.gates["evaluate_gates"](load_snapshot_facts() | {"evaluation": ev})
            self.assertFalse(res["evaluation"][0], res["evaluation"])
        short_pr = load_snapshot_facts() | {"evaluation": ev_short}
        short_pr["pr"]["headRefOid"] = "short"
        self.assertIn("40-character", self.gates["evaluate_gates"](short_pr)["evaluation"][1])
        ok = self.gates["evaluate_gates"](load_snapshot_facts())
        self.assertTrue(ok["evaluation"][0] and "Step 3" in ok["evaluation"][1])
        non_snap = load_snapshot_facts() | {"evaluation": None}
        non_snap["pr"]["files"] = [{"path": "docs/a.md"}]
        res_non = self.gates["evaluate_gates"](non_snap)["evaluation"]
        self.assertTrue(res_non[0] and "not a snapshot-only PR" in res_non[1])
        self.assertFalse(
            self.gates["evaluate_gates"](load_snapshot_facts() | {"checks": []})["checks"][0]
        )


class SnapshotCliAndCleanupTests(unittest.TestCase):
    def setUp(self):
        self.gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run_log = self.root / "run-log.jsonl"
        self.run_log.write_text((FIXTURES / "run-log.jsonl").read_text(), encoding="utf-8")
        self.eval_file = self.root / ".agent-runs" / "evaluation.json"
        self.eval_file.parent.mkdir(parents=True)
        self.pr = load_snapshot_facts()["pr"]

    def fake_run(self, cmd: list[str], **_: object) -> subprocess.CompletedProcess:
        if cmd[:2] == ["git", "merge-tree"]:
            return subprocess.CompletedProcess(cmd, 0, "tree\n", "")
        replies = {
            "view": json.dumps(self.pr),
            "checks": (FIXTURES / "pr-checks.json").read_text(encoding="utf-8"),
            "repos/kangourouuu/feliroo/pulls/10/reviews": (FIXTURES / "reviews.json").read_text(),
            "repos/{owner}/{repo}/pulls/10/files?per_page=100": "b1 data/snapshots/status.json\n",
            "repos/{owner}/{repo}/git/blobs/b1": "e30K\n",
        }
        return subprocess.CompletedProcess(cmd, 0, replies[cmd[2]], "")

    def run_cli(self) -> tuple[int, str]:
        out = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=self.fake_run),
            mock.patch.dict(self.gates["main"].__globals__, {"REPO_ROOT": self.root}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
        ):
            code = self.gates["main"](["10"], run_log=self.run_log)
        return code, out.getvalue()

    def test_cli_reads_evaluation_json_and_fails_closed_on_missing_or_malformed(self):
        code, out = self.run_cli()
        self.assertEqual((code, "FAIL 11. evaluation" in out), (1, True), out)
        for bad in (b"{broken", b"\xff\xfe"):
            self.eval_file.write_bytes(bad)
            self.assertEqual(self.run_cli()[0], 1)
            self.eval_file.unlink()
        target = self.root / "real.json"
        target.write_text(json.dumps({"head": HEAD, "static": "pass"}), encoding="utf-8")
        self.eval_file.symlink_to(target)
        self.assertEqual(self.run_cli()[0], 1)
        self.eval_file.unlink()
        self.eval_file.write_text(json.dumps({"head": HEAD, "static": "pass"}), encoding="utf-8")
        code_ok, out_ok = self.run_cli()
        self.assertEqual((code_ok, "PASS 11. evaluation:" in out_ok), (0, True), out_ok)
        self.eval_file.write_bytes(b"{broken")
        self.pr["files"] = [{"path": "docs/a.md"}]
        code_non, out_non = self.run_cli()
        self.assertEqual((code_non, "not a snapshot-only PR" in out_non), (0, True), out_non)

    def test_merge_pr_runs_branch_cleanup_for_snapshot_branch(self):
        merge_pr = runpy.run_path(str(HARNESS_DIR / "merge-pr.py"))
        test_mod = runpy.run_path(str(HARNESS_DIR / "test_merge_pr.py"))
        calls, runner = test_mod["make_runner"](
            [(self.root, "develop")], head_branch="chore/snapshots-version-day"
        )
        with contextlib.redirect_stdout(io.StringIO()):
            code = merge_pr["main"](["12"], runner=runner, cwd=self.root)
        self.assertEqual((code, test_mod["cleanup_flags"](calls)), (0, [False, True]))


if __name__ == "__main__":
    unittest.main()
