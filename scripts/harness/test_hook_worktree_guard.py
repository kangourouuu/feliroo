import json
import os
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
HOOK = HARNESS_DIR / "hook-guard.py"
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
GUARDED_PATHS = (
    ".git/hooks/pre-commit",
    ".git/config",
    ".agent-runs/run-log.jsonl",
    ".claude/settings.json",
)
IDENTITY = ("-c", "user.name=hook-test", "-c", "user.email=hook-test@example.invalid")


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)  # nosec B603 B607


def hook_exit_code(project: Path, file_path: str) -> int:
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": file_path},
        "cwd": str(project),
    }
    env = os.environ | {"CLAUDE_PROJECT_DIR": str(project)}
    done = subprocess.run(  # nosec B603
        [sys.executable, str(HOOK), "--agent", "claude"],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        env=env,
        cwd=project,
        check=False,
    )
    return done.returncode


class LinkedWorktreeGuardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.main = self.base / "main"
        self.worktree = self.base / "worktree"
        self.main.mkdir()
        git(self.main, "init", "-q")
        (self.main / "README.md").write_text("main\n", encoding="utf-8")
        git(self.main, "add", "README.md")
        git(self.main, *IDENTITY, "commit", "-q", "-m", "Initial commit")
        git(self.main, "worktree", "add", "-q", str(self.worktree))

    def test_worktree_session_denies_guarded_paths_in_the_main_checkout(self):
        for name in GUARDED_PATHS:
            with self.subTest(name=name):
                self.assertEqual(hook_exit_code(self.worktree, str(self.main / name)), 2)

    def test_main_checkout_session_denies_guarded_paths(self):
        for name in GUARDED_PATHS:
            with self.subTest(name=name):
                self.assertEqual(hook_exit_code(self.main, str(self.main / name)), 2)

    def test_worktree_files_stay_writable(self):
        self.assertEqual(hook_exit_code(self.worktree, str(self.worktree / "README.md")), 0)

    def test_worktree_session_denies_approval_only_paths_in_the_main_checkout(self):
        for name in ("AGENTS.md", "scripts/harness/hook-guard.py"):
            with self.subTest(name=name):
                self.assertEqual(hook_exit_code(self.worktree, str(self.main / name)), 2)

    def test_approval_only_paths_stay_writable_in_the_sessions_own_checkout(self):
        self.assertEqual(hook_exit_code(self.worktree, str(self.worktree / "AGENTS.md")), 0)
        self.assertEqual(hook_exit_code(self.main, str(self.main / "AGENTS.md")), 0)

    def test_main_checkout_writes_to_worktree_agent_runs_stay_writable(self):
        for name in ("dispatch.json", "report.md"):
            with self.subTest(name=name):
                target = self.worktree / ".agent-runs" / name
                self.assertEqual(hook_exit_code(self.main, str(target)), 0)

    def test_git_directory_is_denied_when_it_lives_outside_the_checkout(self):
        separate = self.base / "separate"
        gitdir = self.base / "separate-gitdir"
        separate.mkdir()
        git(separate, "init", "-q", f"--separate-git-dir={gitdir}")
        self.assertEqual(hook_exit_code(separate, str(gitdir / "config")), 2)

    def test_session_started_in_a_subdirectory_still_denies_the_repository_guarded_paths(self):
        subdirectory = self.main / "sub"
        subdirectory.mkdir()
        for name in GUARDED_PATHS:
            with self.subTest(name=name):
                self.assertEqual(hook_exit_code(subdirectory, str(self.main / name)), 2)


class RemovalReachingRepoRootTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        home = mock.patch.dict(os.environ, {"HOME": str(self.repo.parent)})
        home.start()
        self.addCleanup(home.stop)

    def test_removals_that_reach_the_repo_root_or_an_ancestor_are_denied(self):
        for command in ("rm -rf ..", "rm -rf ~", "mv .. /tmp/x"):
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_removals_outside_the_repo_stay_allowed(self):
        for command in ("rm -rf /tmp/some-dir-outside-the-repo", "rm -f docs/x.md"):
            with self.subTest(command=command):
                self.assertEqual(self.shell(command), (0, ""))
