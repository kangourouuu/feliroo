import json
import runpy
import subprocess  # nosec B404
import tempfile
import types
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import TestCase

SNAPSHOTS = Path(__file__).resolve().parent
SCRIPT_PATH = SNAPSHOTS / "refresh-branch-state.py"
BRANCH, RUN_DATE = "chore/snapshots-2026-12-30", "2026-12-30"
FIELDS = "number,state,headRefOid,headRefName"
PR_LIST = f"pr list --search head:chore/snapshots- --state all --limit 1000 --json {FIELDS}".split()


def load_module():
    return types.SimpleNamespace(**runpy.run_path(str(SCRIPT_PATH)))


def git(cwd, *args):
    done = subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip() or f"git {args} failed")
    return done.stdout.strip()


class FakeGh:
    def __init__(self, payload):
        if isinstance(payload, list):
            payload = [{"headRefName": BRANCH} | x if isinstance(x, dict) else x for x in payload]
        self.payload = payload
        self.calls = []

    def __call__(self, args):
        self.calls.append(args)
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload if isinstance(self.payload, str) else json.dumps(self.payload)


class BranchStateCase(TestCase):
    def setUp(self):
        self.mod = load_module()
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.origin = root / "origin.git"
        self.repo = root / "repo"
        git(root, "init", "--bare", str(self.origin))
        git(root, "clone", str(self.origin), str(self.repo))
        git(self.repo, "config", "user.name", "Test")
        git(self.repo, "config", "user.email", "test@example.com")
        (self.repo / "f.txt").write_text("base\n", encoding="utf-8")
        git(self.repo, "add", "f.txt")
        git(self.repo, "commit", "-m", "base")
        git(self.repo, "branch", "-M", "develop")
        git(self.repo, "push", "-u", "origin", "develop")
        git(self.origin, "symbolic-ref", "HEAD", "refs/heads/develop")

    def push_snapshot_commit(self, content, keep_local=False):
        git(self.repo, "checkout", "-B", BRANCH, "origin/develop")
        (self.repo / "f.txt").write_text(content, encoding="utf-8")
        git(self.repo, "commit", "-am", "snapshot")
        tip = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "push", "-f", "origin", f"HEAD:refs/heads/{BRANCH}")
        git(self.repo, "checkout", "develop")
        if not keep_local:
            git(self.repo, "branch", "-D", BRANCH)
        return tip

    def remote_tip(self):
        out = git(self.origin, "show-ref", f"refs/heads/{BRANCH}") if self.has_remote() else ""
        return out.split()[0] if out else None

    def has_remote(self):
        done = subprocess.run(  # nosec B603, B607
            ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{BRANCH}"],
            cwd=self.origin,
            check=False,
        )
        return done.returncode == 0


class RefreshBranchStateTests(BranchStateCase):
    def test_open_pull_request_blocks_second_branch(self):
        tip = self.push_snapshot_commit("c1\n")
        gh = FakeGh([{"number": 7, "state": "OPEN", "headRefOid": tip}])
        with self.assertRaises(self.mod.BranchStateError):
            self.mod.inspect_branch_state(self.repo, gh=gh)
        self.assertEqual(gh.calls, [PR_LIST])
        self.assertEqual(self.remote_tip(), tip)

    def test_run_refused_when_open_pull_request_uses_branch(self):
        other_oid = "a" * 40
        for push in (False, True):
            tip = self.push_snapshot_commit("c1\n") if push else None
            gh = FakeGh([{"number": 8, "state": "OPEN", "headRefOid": other_oid}])
            with redirect_stderr(StringIO()) as err:
                code = self.mod.main(["--repo", str(self.repo)], gh=gh)
            self.assertEqual((code, "#8" in err.getvalue(), self.remote_tip()), (1, True, tip))

    def test_branch_without_pull_request_is_resumed_not_deleted(self):
        tip = self.push_snapshot_commit("c1\n")
        gh = FakeGh([])
        with redirect_stdout(StringIO()) as out:
            code = self.mod.main(["--repo", str(self.repo), "--delete-leftover"], gh=gh)
        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual((payload["action"], payload["remote_tip"]), ("resume", tip))
        self.assertEqual(self.remote_tip(), tip)

    def test_older_merged_pull_request_does_not_block_resume(self):
        old_tip = self.push_snapshot_commit("c1\n")
        new_tip = self.push_snapshot_commit("c2\n")
        gh = FakeGh([{"number": 3, "state": "MERGED", "headRefOid": old_tip}])
        state = self.mod.inspect_branch_state(self.repo, gh=gh)
        expected = ("resume", new_tip, None)
        self.assertEqual((state.action, state.remote_tip, state.matching_pr), expected)
        self.assertEqual(state.branch, BRANCH)
        self.assertEqual(self.remote_tip(), new_tip)

    def test_branch_merged_in_ui_is_deleted_not_resumed(self):
        tip = self.push_snapshot_commit("c1\n", keep_local=True)
        gh = FakeGh([{"number": 9, "state": "MERGED", "headRefOid": tip}])
        with redirect_stdout(StringIO()) as out:
            code = self.mod.main(["--repo", str(self.repo)], gh=gh)
        self.assertEqual((code, json.loads(out.getvalue())["action"]), (0, "delete_leftover"))
        self.assertEqual(self.remote_tip(), tip)
        self.mod.delete_leftover_branch(self.repo, BRANCH)
        self.assertIsNone(self.remote_tip())
        self.assertEqual(git(self.repo, "branch", "--list", BRANCH), "")

    def test_merged_branch_deleted_at_next_cycle(self):
        tip = self.push_snapshot_commit("c1\n")
        gh = FakeGh([{"number": 10, "state": "MERGED", "headRefOid": tip}])
        with redirect_stdout(StringIO()) as out:
            code = self.mod.main(["--repo", str(self.repo), "--delete-leftover"], gh=gh)
        self.assertEqual((code, json.loads(out.getvalue())["action"]), (0, "delete_leftover"))
        self.assertIsNone(self.remote_tip())
        next_state = self.mod.inspect_branch_state(self.repo, gh=gh)
        self.assertEqual(next_state.action, "new_cycle")

    def test_leftover_branch_deleted_when_no_open_pull_request(self):
        tip = self.push_snapshot_commit("c1\n")
        gh = FakeGh([{"number": 11, "state": "CLOSED", "headRefOid": tip}])
        with redirect_stdout(StringIO()) as out:
            code = self.mod.main(["--repo", str(self.repo), "--delete-leftover"], gh=gh)
        self.assertEqual((code, json.loads(out.getvalue())["matching_pr"]), (0, 11))
        self.assertIsNone(self.remote_tip())
        self.mod.delete_leftover_branch(self.repo, BRANCH)

    def test_new_cycle_when_no_remote_branch_and_no_open_pr(self):
        gh = FakeGh([{"number": 1, "state": "MERGED", "headRefOid": "b" * 40}])
        with redirect_stdout(StringIO()) as out:
            code = self.mod.main(["--repo", str(self.repo), "--run-date", RUN_DATE], gh=gh)
        self.assertEqual(code, 0)
        exp = {"action": "new_cycle", "branch": BRANCH, "remote_tip": None, "matching_pr": None}
        self.assertEqual(json.loads(out.getvalue()), exp)

    def test_stops_on_gh_failure_truncation_or_bad_payloads(self):
        bad_prs = [
            self.mod.BranchStateError("gh failed"),
            "{not json",
            "{}",
            [1],
            [{"number": True, "state": "OPEN", "headRefOid": "a" * 40}],
            [{"number": 1, "state": "OPEN"}],
            [{"number": 1, "state": "DRAFT", "headRefOid": "a" * 40}],
            [{"number": 1, "state": "MERGED", "headRefOid": "short"}],
            [{"number": 1, "state": "OPEN", "headRefOid": "a" * 40, "headRefName": ""}],
            [{"number": n, "state": "MERGED", "headRefOid": "a" * 40} for n in range(1000)],
        ]
        for payload in bad_prs:
            with self.assertRaises(self.mod.BranchStateError):
                self.mod.inspect_branch_state(self.repo, gh=FakeGh(payload))

    def test_stops_on_git_error_or_bad_ls_remote_output(self):
        git(self.repo, "remote", "set-url", "origin", str(self.origin / "missing"))
        gh = FakeGh([])
        with self.assertRaises(self.mod.BranchStateError):
            self.mod.inspect_branch_state(self.repo, gh=gh)
        self.assertEqual(gh.calls, [])
        bad_outputs = (
            "a\nb\n",
            f"{'a' * 40}\trefs/heads/{BRANCH}\n{'b' * 40}\trefs/heads/{BRANCH}\n",
            f"{'a' * 40} refs/heads/{BRANCH}\n",
            f"{'z' * 40}\trefs/heads/{BRANCH}\n",
            f"{'a' * 40}\trefs/heads/develop\n",
        )
        for bad in bad_outputs:
            with self.assertRaises(self.mod.BranchStateError):
                self.mod.read_remote_tips(self.repo, git_runner=lambda _r, _a, out=bad: out)
