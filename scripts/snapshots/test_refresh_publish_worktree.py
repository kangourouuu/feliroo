import contextlib
import importlib.util
import os
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from typing import Any

SNAPSHOTS_DIR = Path(__file__).resolve().parent
RUN_DATE, BRANCH = "2026-12-30", "chore/snapshots-2026-12-30"


def load_module() -> Any:
    path = SNAPSHOTS_DIR / "refresh-publish-worktree.py"
    spec = importlib.util.spec_from_file_location("refresh_publish_worktree", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> str:
    merged = dict(os.environ) | (env or {})
    done = subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=cwd, env=merged, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def make_spy(recorded: list[list[str]]) -> Any:
    def spy(cmd: list[str], cwd: Path, env: dict[str, str] | None) -> Any:
        recorded.append(cmd)
        return subprocess.run(  # nosec B603
            cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False
        )

    return spy


class RefreshPublishWorktreeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "empty-home"
        self.home.mkdir()
        who = {"GIT_AUTHOR_NAME": "Test Setup", "GIT_AUTHOR_EMAIL": "setup@example.test"}
        who |= {"GIT_COMMITTER_NAME": "Test Setup", "GIT_COMMITTER_EMAIL": "setup@example.test"}
        self.git_env = {"HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1"} | who
        self.bare = self.root / "origin.git"
        self.bare.mkdir()
        run_git(self.bare, "init", "--bare", "--initial-branch=develop", env=self.git_env)
        self.seed = self.root / "seed"
        run_git(self.root, "clone", str(self.bare), str(self.seed), env=self.git_env)
        (self.seed / "README.md").write_text("seed\n", encoding="utf-8")
        run_git(self.seed, "add", "README.md", env=self.git_env)
        run_git(self.seed, "commit", "-m", "[chore] Seed repo", env=self.git_env)
        run_git(self.seed, "push", "-u", "origin", "develop", env=self.git_env)
        self.approved_commit = run_git(self.seed, "rev-parse", "HEAD", env=self.git_env)
        self.checkout = self.root / "feliroo"
        run_git(self.root, "clone", str(self.bare), str(self.checkout), env=self.git_env)
        run_git(self.checkout, "checkout", "--detach", self.approved_commit, env=self.git_env)
        self.worktree = self.root / "state" / "publish-worktree"
        self.mod = load_module()

    def push_branch_commit(self, branch: str, filename: str, content: str, message: str) -> str:
        if branch != "develop":
            run_git(self.seed, "checkout", "-b", branch, env=self.git_env)
        target = self.seed / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        run_git(self.seed, "add", filename, env=self.git_env)
        run_git(self.seed, "commit", "-m", message, env=self.git_env)
        run_git(self.seed, "push", "origin", branch, env=self.git_env)
        sha = run_git(self.seed, "rev-parse", "HEAD", env=self.git_env)
        if branch != "develop":
            run_git(self.seed, "checkout", "develop", env=self.git_env)
        return sha

    def test_branch_name_uses_dated_snapshot_pattern(self) -> None:
        b = BRANCH
        self.assertFalse(hasattr(self.mod, "SNAPSHOT_BRANCH"))
        res = self.mod.prepare_publish_worktree(self.checkout, self.worktree, run_date=RUN_DATE)
        got = run_git(res.worktree, "rev-parse", "--abbrev-ref", "HEAD", env=self.git_env)
        self.assertEqual((b, b), (res.branch, got))
        self.assertTrue(res.snapshots_dir.is_dir())
        self.assertEqual(self.worktree.resolve() / "data" / "snapshots", res.snapshots_dir)

    def test_branch_created_from_origin_develop_after_fetch(self) -> None:
        newer = self.push_branch_commit("develop", "data/sources.yaml", "sources: []\n", "update")
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        head = run_git(result.worktree, "rev-parse", "HEAD", env=self.git_env)
        self.assertEqual((newer, newer), (result.start_tip, head))
        self.assertEqual("sources: []\n", (result.worktree / "data" / "sources.yaml").read_text())

    def test_approved_checkout_head_unchanged_by_publish(self) -> None:
        self.push_branch_commit("develop", "data/sources.yaml", "sources: []\n", "[chore] Update")
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        (result.snapshots_dir / "example.md").write_text("saved\n", encoding="utf-8")
        commit_sha = self.mod.commit_snapshots(result.worktree)
        self.assertNotEqual(result.start_tip, commit_sha)
        self.assertEqual(self.approved_commit, run_git(self.checkout, "rev-parse", "HEAD"))
        self.assertEqual("", run_git(self.checkout, "status", "--porcelain"))
        with self.assertRaises(subprocess.CalledProcessError):
            run_git(self.checkout, "symbolic-ref", "-q", "HEAD")

    def test_previous_partial_writes_discarded_before_next_run(self) -> None:
        first = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        (first.snapshots_dir / "partial.md").write_text("incomplete\n", encoding="utf-8")
        (first.worktree / "README.md").write_text("dirty\n", encoding="utf-8")
        second = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        self.assertFalse((second.snapshots_dir / "partial.md").exists())
        self.assertEqual("seed\n", (second.worktree / "README.md").read_text(encoding="utf-8"))
        self.assertEqual("", run_git(second.worktree, "status", "--porcelain"))

    def test_deleting_missing_branch_is_not_an_error(self) -> None:
        self.mod.delete_snapshot_branch(self.checkout, BRANCH)
        self.assertEqual("", run_git(self.checkout, "branch", "--list", BRANCH))

    def test_commit_identity_is_set_on_commit_command(self) -> None:
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        (result.snapshots_dir / "a.md").write_text("content\n", encoding="utf-8")
        recorded: list[list[str]] = []
        clean_env = {"HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1", "PATH": os.environ["PATH"]}
        sha = self.mod.commit_snapshots(result.worktree, env=clean_env, runner=make_spy(recorded))
        commit_cmds = [cmd for cmd in recorded if "commit" in cmd]
        self.assertEqual(1, len(commit_cmds))
        email = "370515639+quockhanhnguyenn20@users.noreply.github.com"
        self.assertIn("user.name=quockhanhnguyenn20", commit_cmds[0])
        self.assertIn(f"user.email={email}", commit_cmds[0])
        identity = run_git(result.worktree, "log", "-1", "--format=%H%n%an%n%ae", env=self.git_env)
        self.assertEqual([sha, "quockhanhnguyenn20", email], identity.splitlines())

    def test_commit_subject_is_chore_refresh(self) -> None:
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        (result.snapshots_dir / "a.md").write_text("content\n", encoding="utf-8")
        self.mod.commit_snapshots(result.worktree)
        subject = run_git(result.worktree, "log", "-1", "--format=%s", env=self.git_env)
        self.assertEqual("[chore] Refresh official snapshots", subject)

    def test_resume_uses_remote_branch_tip(self) -> None:
        branch, wt, fn = BRANCH, self.worktree, self.mod.prepare_publish_worktree
        tip = self.push_branch_commit(branch, "data/snapshots/page.md", "resumed\n", "[chore] R")
        self.push_branch_commit("develop", "README.md", "newer\n", "[chore] Newer develop")
        res = fn(self.checkout, wt, mode="resume", remote_tip=tip, branch=branch)
        self.assertEqual(tip, res.start_tip)
        self.assertEqual("resumed\n", (res.snapshots_dir / "page.md").read_text())

    def test_leftover_deletes_remote_and_local_branch_before_recreate(self) -> None:
        branch, fn = BRANCH, self.mod.prepare_publish_worktree
        self.push_branch_commit(branch, "old.txt", "old\n", "[chore] Old snapshot")
        run_git(self.checkout, "fetch", "origin", env=self.git_env)
        run_git(self.checkout, "branch", branch, f"origin/{branch}", env=self.git_env)
        tip = self.push_branch_commit("develop", "README.md", "fresh\n", "[chore] Fresh develop")
        result = fn(self.checkout, self.worktree, mode="leftover", branch=branch)
        self.assertEqual(tip, result.start_tip)
        self.assertFalse((result.worktree / "old.txt").exists())
        self.assertEqual("", run_git(self.checkout, "ls-remote", "--heads", "origin", branch))

    def test_invalid_arguments_and_git_failures_raise(self) -> None:
        bad = [(self.checkout, {}), (self.worktree, {"mode": "resume"})]
        for wt, kwargs in [*bad, (self.worktree, {"mode": "unknown"})]:
            with self.assertRaises(ValueError):
                self.mod.prepare_publish_worktree(self.checkout, wt, **kwargs)
        with self.assertRaises(self.mod.WorktreeError):
            self.mod.prepare_publish_worktree(self.root / "missing-repo", self.worktree)

    def test_delete_snapshot_branch_uses_full_ref_and_deletes_local(self) -> None:
        b = BRANCH
        h, t, bk = f"refs/heads/{b}", f"refs/tags/{b}", f"refs/heads/backup/{b}"
        run_git(self.seed, "push", "origin", f"HEAD:{bk}", f"HEAD:{t}", env=self.git_env)
        run_git(self.checkout, "branch", b, "HEAD", env=self.git_env)
        self.mod.delete_snapshot_branch(self.checkout, b, env=self.git_env)
        self.assertEqual("", run_git(self.checkout, "branch", "--list", b))
        self.assertNotEqual("", run_git(self.checkout, "ls-remote", "origin", t))
        run_git(self.seed, "push", "origin", f"HEAD:{h}", env=self.git_env)
        calls: list[list[str]] = []
        self.mod.delete_snapshot_branch(self.checkout, b, env=self.git_env, runner=make_spy(calls))
        ls_cmd, rm_cmd = ["--heads", "origin", h], ["origin", "--delete", h]
        self.assertTrue(any(c[-3:] == ls_cmd for c in calls))
        self.assertTrue(any(c[-3:] == rm_cmd for c in calls))
        self.assertEqual("", run_git(self.checkout, "ls-remote", "--heads", "origin", h))
        self.assertNotEqual("", run_git(self.checkout, "ls-remote", "--heads", "origin", bk))

    def test_prepare_resolves_relative_worktree_from_separate_cwd(self) -> None:
        (state_dir := self.root / "state").mkdir()
        wt, fn = (state_dir / "publish-wt").resolve(), self.mod.prepare_publish_worktree
        calls: list[list[str]] = []
        with contextlib.chdir(state_dir):
            res = fn(self.checkout, Path("publish-wt"), run_date=RUN_DATE, runner=make_spy(calls))
        cmd = ["git", "-C", str(self.checkout.resolve()), "worktree", "add"]
        self.assertEqual(wt, res.worktree)
        self.assertTrue((wt / ".git").exists() and not (self.checkout / "publish-wt").exists())
        self.assertIn([*cmd, "-B", BRANCH, str(wt), "origin/develop"], calls)
        self.assertIn(["git", "-C", str(wt), "rev-parse", "HEAD"], calls)
