import importlib.util
import os
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from typing import Any

SNAPSHOTS_DIR = Path(__file__).resolve().parent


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


class RefreshPublishWorktreeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.root / "empty-home"
        self.home.mkdir()
        self.git_env = {
            "HOME": str(self.home),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test Setup",
            "GIT_AUTHOR_EMAIL": "setup@example.test",
            "GIT_COMMITTER_NAME": "Test Setup",
            "GIT_COMMITTER_EMAIL": "setup@example.test",
        }
        self.bare = self.root / "origin.git"
        self.bare.mkdir()
        run_git(self.bare, "init", "--bare", "--initial-branch=develop", env=self.git_env)

        seed = self.root / "seed"
        run_git(self.root, "clone", str(self.bare), str(seed), env=self.git_env)
        (seed / "README.md").write_text("seed\n", encoding="utf-8")
        run_git(seed, "add", "README.md", env=self.git_env)
        run_git(seed, "commit", "-m", "[chore] Seed repo", env=self.git_env)
        run_git(seed, "push", "-u", "origin", "develop", env=self.git_env)
        self.seed = seed
        self.approved_commit = run_git(seed, "rev-parse", "HEAD", env=self.git_env)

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

    def test_branch_name_is_chore_snapshots_version_day(self) -> None:
        self.assertEqual("chore/snapshots-version-day", self.mod.SNAPSHOT_BRANCH)
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        branch = run_git(result.worktree, "rev-parse", "--abbrev-ref", "HEAD", env=self.git_env)
        self.assertEqual("chore/snapshots-version-day", result.branch)
        self.assertEqual("chore/snapshots-version-day", branch)
        self.assertTrue(result.snapshots_dir.is_dir())
        self.assertEqual(self.worktree / "data" / "snapshots", result.snapshots_dir)

    def test_branch_created_from_origin_develop_after_fetch(self) -> None:
        newer = self.push_branch_commit(
            "develop", "data/sources.yaml", "sources: []\n", "[chore] Update"
        )
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        head = run_git(result.worktree, "rev-parse", "HEAD", env=self.git_env)
        self.assertEqual(newer, result.start_tip)
        self.assertEqual(newer, head)
        self.assertEqual("sources: []\n", (result.worktree / "data" / "sources.yaml").read_text())

    def test_approved_checkout_head_unchanged_by_publish(self) -> None:
        self.push_branch_commit("develop", "data/sources.yaml", "sources: []\n", "[chore] Update")
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        (result.snapshots_dir / "example.md").write_text("saved\n", encoding="utf-8")
        commit_sha = self.mod.commit_snapshots(result.worktree)
        self.assertNotEqual(result.start_tip, commit_sha)
        self.assertEqual(self.approved_commit, run_git(self.checkout, "rev-parse", "HEAD"))
        self.assertEqual("", run_git(self.checkout, "status", "--porcelain"))
        detached = subprocess.run(  # nosec B603, B607
            ["git", "-C", str(self.checkout), "symbolic-ref", "-q", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(1, detached.returncode)

    def test_previous_partial_writes_discarded_before_next_run(self) -> None:
        first = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        stale_file = first.snapshots_dir / "partial.md"
        stale_file.write_text("incomplete\n", encoding="utf-8")
        (first.worktree / "README.md").write_text("dirty\n", encoding="utf-8")

        second = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        self.assertFalse((second.snapshots_dir / "partial.md").exists())
        self.assertEqual("seed\n", (second.worktree / "README.md").read_text(encoding="utf-8"))
        self.assertEqual("", run_git(second.worktree, "status", "--porcelain"))

    def test_deleting_missing_branch_is_not_an_error(self) -> None:
        self.mod.delete_snapshot_branch(self.checkout, self.mod.SNAPSHOT_BRANCH)
        branches = run_git(self.checkout, "branch", "--list", self.mod.SNAPSHOT_BRANCH)
        self.assertEqual("", branches)

    def test_commit_identity_is_set_on_commit_command(self) -> None:
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        (result.snapshots_dir / "a.md").write_text("content\n", encoding="utf-8")
        recorded: list[list[str]] = []
        clean_env = {"HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1", "PATH": os.environ["PATH"]}

        def spy_runner(
            cmd: list[str], cwd: Path, env: dict[str, str] | None
        ) -> subprocess.CompletedProcess[str]:
            recorded.append(cmd)
            return subprocess.run(  # nosec B603
                cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False
            )

        sha = self.mod.commit_snapshots(result.worktree, env=clean_env, runner=spy_runner)
        commit_cmds = [cmd for cmd in recorded if "commit" in cmd]
        self.assertEqual(1, len(commit_cmds))
        cmd = commit_cmds[0]
        self.assertIn("user.name=quockhanhnguyenn20", cmd)
        self.assertIn("user.email=370515639+quockhanhnguyenn20@users.noreply.github.com", cmd)
        identity = run_git(result.worktree, "log", "-1", "--format=%H%n%an%n%ae", env=self.git_env)
        self.assertEqual(
            [sha, "quockhanhnguyenn20", "370515639+quockhanhnguyenn20@users.noreply.github.com"],
            identity.splitlines(),
        )

    def test_commit_subject_is_chore_refresh(self) -> None:
        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree)
        (result.snapshots_dir / "a.md").write_text("content\n", encoding="utf-8")
        self.mod.commit_snapshots(result.worktree)
        subject = run_git(result.worktree, "log", "-1", "--format=%s", env=self.git_env)
        self.assertEqual("[chore] Refresh official snapshots", subject)

    def test_resume_uses_remote_branch_tip(self) -> None:
        remote_tip = self.push_branch_commit(
            self.mod.SNAPSHOT_BRANCH,
            "data/snapshots/page.md",
            "resumed\n",
            "[chore] Refresh official snapshots",
        )
        self.push_branch_commit("develop", "README.md", "newer\n", "[chore] Newer develop")
        result = self.mod.prepare_publish_worktree(
            self.checkout, self.worktree, mode="resume", remote_tip=remote_tip
        )
        self.assertEqual(remote_tip, result.start_tip)
        self.assertEqual("resumed\n", (result.snapshots_dir / "page.md").read_text())

    def test_leftover_deletes_remote_and_local_branch_before_recreate(self) -> None:
        self.push_branch_commit(
            self.mod.SNAPSHOT_BRANCH, "old.txt", "old\n", "[chore] Old snapshot"
        )
        run_git(self.checkout, "fetch", "origin", env=self.git_env)
        branch = self.mod.SNAPSHOT_BRANCH
        run_git(self.checkout, "branch", branch, f"origin/{branch}", env=self.git_env)
        develop_tip = self.push_branch_commit(
            "develop", "README.md", "fresh\n", "[chore] Fresh develop"
        )

        result = self.mod.prepare_publish_worktree(self.checkout, self.worktree, mode="leftover")
        self.assertEqual(develop_tip, result.start_tip)
        self.assertFalse((result.worktree / "old.txt").exists())
        self.assertEqual("", run_git(self.checkout, "ls-remote", "--heads", "origin", branch))

    def test_invalid_arguments_and_git_failures_raise(self) -> None:
        with self.assertRaises(ValueError):
            self.mod.prepare_publish_worktree(self.checkout, self.checkout)
        with self.assertRaises(ValueError):
            self.mod.prepare_publish_worktree(self.checkout, self.worktree, mode="resume")
        with self.assertRaises(ValueError):
            self.mod.prepare_publish_worktree(self.checkout, self.worktree, mode="unknown")
        with self.assertRaises(self.mod.WorktreeError):
            self.mod.prepare_publish_worktree(self.root / "missing-repo", self.worktree)
