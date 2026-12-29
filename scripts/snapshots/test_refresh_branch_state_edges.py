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
        git_out = f"{tip}\t{MOD.REMOTE_REF}\n"
        for bad_number in (True, "bad"):
            payload = json.dumps([{"number": bad_number, "state": "MERGED", "headRefOid": tip}])
            with self.assertRaises(MOD.BranchStateError):
                MOD.inspect_branch_state(
                    Path("."), gh=lambda _a, p=payload: p, git_runner=lambda _r, _a: git_out
                )
