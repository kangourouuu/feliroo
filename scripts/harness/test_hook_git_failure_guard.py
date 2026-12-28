import json
import os
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
HOOK = HARNESS_DIR / "hook-guard.py"
IDENTITY = ("-c", "user.name=hook-test", "-c", "user.email=hook-test@example.invalid")


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)  # nosec B603 B607


def hook_result(project: Path, file_path: str, path: str) -> subprocess.CompletedProcess:
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": file_path},
        "cwd": str(project),
    }
    env = os.environ | {"CLAUDE_PROJECT_DIR": str(project), "PATH": path}
    return subprocess.run(  # nosec B603
        [sys.executable, str(HOOK), "--agent", "claude"],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        env=env,
        cwd=project,
        check=False,
    )


class GitFailureGuardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.main = self.base / "main"
        self.worktree = self.base / "worktree"
        self.empty_bin = self.base / "empty-bin"
        self.empty_bin.mkdir()
        self.main.mkdir()
        git(self.main, "init", "-q")
        (self.main / "README.md").write_text("main\n", encoding="utf-8")
        git(self.main, "add", "README.md")
        git(self.main, *IDENTITY, "commit", "-q", "-m", "Initial commit")
        git(self.main, "worktree", "add", "-q", str(self.worktree))

    def test_missing_git_denies_a_main_checkout_write_from_a_worktree(self):
        done = hook_result(self.worktree, str(self.main / ".git" / "config"), str(self.empty_bin))
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("git", done.stderr)

    def test_hanging_git_denies_a_main_checkout_write_from_a_worktree(self):
        stub_bin = self.base / "stub-bin"
        stub_bin.mkdir()
        stub = stub_bin / "git"
        stub.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
        stub.chmod(0o755)
        path = f"{stub_bin}{os.pathsep}{os.environ.get('PATH', '')}"
        done = hook_result(self.worktree, str(self.main / ".git" / "config"), path)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("git", done.stderr)

    def test_project_without_a_git_entry_falls_back_to_its_root(self):
        plain = self.base / "plain"
        plain.mkdir()
        done = hook_result(plain, str(plain / "README.md"), str(self.empty_bin))
        self.assertEqual(done.returncode, 0, done.stderr)
