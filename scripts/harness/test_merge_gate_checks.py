import contextlib
import io
import json
import runpy
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
TEST_MERGE_PR = runpy.run_path(str(HARNESS_DIR / "test_merge_pr.py"))
CP, REPO = subprocess.CompletedProcess, "kangourouuu/feliroo"
RUN_URL = f"https://github.com/{REPO}/actions/runs"


def row(name: str, bucket: str, state: str, run: str = "", link: str = "") -> dict[str, str]:
    url = link or (f"{RUN_URL}/{run}/job/1" if run else "")
    return {"name": name, "bucket": bucket, "state": state, "link": url}


def make_runner(replies: list[tuple[int, str, str]], **opts: Any) -> tuple[list[list[str]], Any]:
    calls, it = [], iter(replies)

    def runner(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[:3] == ["gh", "pr", "checks"]:
            return CP(args, *next(it))
        if args[:3] == ["gh", "run", "rerun"]:
            return CP(args, 0, "", "")
        if args == ["git", "fetch", "origin", "--prune"]:
            return CP(args, opts.get("fetch_code", 0), "", "fetch failed")
        if args == ["git", "merge", "--ff-only", "origin/develop"]:
            return CP(args, opts.get("ff_code", 0), "", "cannot fast-forward")
        raise AssertionError(f"unexpected command: {args}")

    return calls, runner


class MergeGateChecksTests(unittest.TestCase):
    def setUp(self) -> None:
        mod = runpy.run_path(str(HARNESS_DIR / "merge-gate-checks.py"))
        self.wait, self.update_develop = mod["wait_for_merge_gates"], mod["update_local_develop"]
        self.MergeError = mod["MergeError"]
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.sleeps: list[float] = []

    def test_polling_and_rerun_newest_once_only(self) -> None:
        rows = [row("merge-gates", "fail", "F", "100"), row("merge-gates", "pass", "S", "200")]
        calls, runner = make_runner([(0, json.dumps(rows), "")])
        self.wait(12, runner, self.cwd, sleep=self.sleeps.append, attempt_limit=3)
        self.assertEqual(calls, [["gh", "pr", "checks", "12", "--json", "name,bucket,state,link"]])
        first_rows = [
            row("merge-gates", "fail", "F", "100"),
            row("merge-gates", "fail", "F", "52411397892"),
            row("code-evidence", "fail", "F", "52411397894"),
        ]
        first = json.dumps(first_rows)
        p = json.dumps([row("merge-gates", "pending", "IN_PROGRESS", "52411397892")])
        ok = json.dumps([row("merge-gates", "pass", "SUCCESS", "52411397892")])
        c2, r2 = make_runner([(1, first, ""), (8, p, ""), (0, ok, "")])
        self.wait(12, r2, self.cwd, sleep=self.sleeps.append, attempt_limit=4, poll_interval=5.0)
        self.assertEqual(self.sleeps, [5.0, 5.0])
        want = [["gh", "run", "rerun", "52411397892", "--repo", REPO, "--failed"]]
        self.assertEqual([c for c in c2 if c[:3] == ["gh", "run", "rerun"]], want)
        self.assertFalse(any({"--admin", "--no-verify", "--force", "-f"} & set(c) for c in c2))

    def test_error_cases_raise_merge_error(self) -> None:
        _, missing = make_runner([(0, json.dumps([row("harness-checks", "pass", "S", "1")]), "")])
        with self.assertRaisesRegex(self.MergeError, "merge-gates"):
            self.wait(12, missing, self.cwd, sleep=self.sleeps.append, attempt_limit=2)
        for bad in ("", "https://example.com/status", f"{RUN_URL}/20abc/job/1"):
            c, r = make_runner([(1, json.dumps([row("merge-gates", "fail", "F", link=bad)]), "")])
            with self.assertRaisesRegex(self.MergeError, "numeric"):
                self.wait(12, r, self.cwd, sleep=self.sleeps.append, attempt_limit=2)
            self.assertEqual(len(c), 1)
        failed = json.dumps([row("merge-gates", "fail", "FAILURE", "555")])
        fc, fr = make_runner([(1, failed, ""), (1, failed, "")])
        with self.assertRaisesRegex(self.MergeError, "555"):
            self.wait(12, fr, self.cwd, sleep=self.sleeps.append, attempt_limit=5)
        self.assertEqual(len([c for c in fc if c[:3] == ["gh", "run", "rerun"]]), 1)
        pending = json.dumps([row("merge-gates", "pending", "IN_PROGRESS", "777")])
        _, pr = make_runner([(8, pending, ""), (8, pending, "")])
        with self.assertRaisesRegex(self.MergeError, "attempt limit"):
            self.wait(12, pr, self.cwd, sleep=self.sleeps.append, attempt_limit=2)

    def test_update_develop_and_merge_pr_integration(self) -> None:
        calls, runner = make_runner([])
        self.update_develop(runner, self.cwd)
        self.assertEqual(calls[0], ["git", "fetch", "origin", "--prune"])
        self.assertEqual(calls[1], ["git", "merge", "--ff-only", "origin/develop"])
        for kw, msg in (({"fetch_code": 1}, "git fetch"), ({"ff_code": 1}, "ff-only")):
            _, bad = make_runner([], **kw)
            with self.assertRaisesRegex(self.MergeError, msg):
                self.update_develop(bad, self.cwd)
        seq = [[row("merge-gates", "fail", "F", "99")], [row("merge-gates", "pass", "S", "99")]]
        opts = {"gate_codes": [1, 0], "gate_first_stdout": "FAIL 5. checks: merge-gates\n"} | {
            "checks_seq": seq
        }
        for args, ok in ((opts, True), ({"ff_code": 1, "ff_stderr": "diverged"}, False)):
            mc, mr = TEST_MERGE_PR["make_runner"]([(self.cwd, "develop")], **args)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                c = runpy.run_path(str(HARNESS_DIR / "merge-pr.py"))["main"](
                    ["12"], runner=mr, cwd=self.cwd, sleep=lambda _: None
                )
            self.assertEqual(c == 0, ok, out.getvalue())
            self.assertIn("already merged" if not ok else "PASS", out.getvalue())
            if ok:
                self.assertIn(["gh", "run", "rerun", "99", "--repo", REPO, "--failed"], mc)


if __name__ == "__main__":
    unittest.main()
