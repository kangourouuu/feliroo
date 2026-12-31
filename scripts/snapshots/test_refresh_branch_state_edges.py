import json
import runpy
import tempfile
import types
from contextlib import chdir, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import TestCase, mock

SCRIPT = Path(__file__).resolve().with_name("refresh-branch-state.py")
MOD = types.SimpleNamespace(**runpy.run_path(str(SCRIPT)))
B30, B27 = "chore/snapshots-2026-12-30", "chore/snapshots-2026-12-27"


class RefreshBranchStateEdgeTests(TestCase):
    @mock.patch("subprocess.run")
    def test_run_gh_errors_and_success(self, run):
        kw = {"cwd": Path("/srv/feliroo"), "capture_output": True, "text": True, "check": False}
        run.return_value = mock.Mock(returncode=0, stdout="[]", stderr="")
        self.assertEqual(MOD.run_gh(MOD.PR_LIST_COMMAND, cwd=kw["cwd"]), "[]")
        run.assert_called_with(["gh", *MOD.PR_LIST_COMMAND], **kw)
        run.return_value = mock.Mock(returncode=1, stdout="", stderr="auth error")
        with self.assertRaises(MOD.BranchStateError):
            MOD.run_gh(MOD.PR_LIST_COMMAND, cwd=kw["cwd"])
        run.assert_called_with(["gh", *MOD.PR_LIST_COMMAND], **kw)

    def test_default_gh_uses_repo_cwd_from_non_repo_directory(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        repo = root / "repo"
        repo.mkdir()
        out = StringIO()
        with chdir(root), mock.patch("subprocess.run") as run, redirect_stdout(out):
            run.return_value = mock.Mock(returncode=0, stdout="[]", stderr="")
            code = MOD.main(["--repo", str(repo)], git_runner=lambda _r, _a: "")
        self.assertEqual((code, json.loads(out.getvalue())["action"]), (0, "new_cycle"))
        kw = {"cwd": repo, "capture_output": True, "text": True, "check": False}
        run.assert_called_once_with(["gh", *MOD.PR_LIST_COMMAND], **kw)

    def test_merged_pr_rejects_non_strict_int_number(self):
        tip = "a" * 40
        git_out = f"{tip}\trefs/heads/{B30}\n"
        for bad_number in (True, "bad"):
            row = {"number": bad_number, "state": "MERGED", "headRefOid": tip, "headRefName": B30}
            payload = json.dumps([row])
            with self.assertRaises(MOD.BranchStateError):
                MOD.inspect_branch_state(
                    Path("."), gh=lambda _a, p=payload: p, git_runner=lambda _r, _a: git_out
                )

    def test_midnight_resume_open_pr_and_version_day(self):
        t, fn, vd = "a" * 40, MOD.inspect_branch_state, "chore/snapshots-version-day"
        r30, rv = f"{t}\trefs/heads/{B30}\n", f"{t}\trefs/heads/{vd}\n{t}\trefs/heads/{B27}\n"
        s1 = fn(Path("."), lambda *_: "[]", lambda *_: r30, run_date="2026-12-31")
        op = json.dumps([{"number": 12, "state": "OPEN", "headRefOid": t, "headRefName": B27}])
        with self.assertRaisesRegex(MOD.BranchStateError, r"#12"):
            fn(Path("."), lambda *_: op, lambda *_: r30)
        p1 = {"number": 2, "state": "OPEN", "headRefOid": t, "headRefName": vd}
        p2 = {"number": 3, "state": "MERGED", "headRefOid": t, "headRefName": B27}
        s2 = fn(Path("."), lambda *_: json.dumps([p1, p2]), lambda *_: rv)
        self.assertEqual((s2.action, s2.branch, s2.matching_pr), ("delete_leftover", B27, 3))
        self.assertRaises(MOD.BranchStateError, MOD.delete_leftover_branch, Path("."), vd)
        two = f"{t}\trefs/heads/{B27}\n{t}\trefs/heads/{B30}\n"
        m30 = json.dumps([p2 | {"headRefName": B30}])
        s3, s4 = (fn(Path("."), lambda *_, p=p: p, lambda *_: two) for p in ("[]", m30))
        self.assertEqual((s1.branch, s3.branch, s4.action, s4.branch), (B30, B30, "resume", B27))
