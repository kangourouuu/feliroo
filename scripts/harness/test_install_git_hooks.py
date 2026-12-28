import os
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
INSTALLER = HARNESS_DIR / "install-git-hooks.py"


def git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(  # nosec B603, B607
        ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=False
    )


class InstallGitHooksTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "--quiet")
        (self.repo / ".githooks").mkdir()
        self.global_config = self.root / "global.gitconfig"
        self.global_config.write_text("[user]\n\tname = keep\n", encoding="utf-8")
        self.env = os.environ | {
            "GIT_CONFIG_GLOBAL": str(self.global_config),
            "GIT_CONFIG_NOSYSTEM": "1",
        }

    def run_installer(self):
        return subprocess.run(  # nosec B603
            [sys.executable, str(INSTALLER)],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )

    def local_hooks_path(self):
        done = git(self.repo, "config", "--local", "--get", "core.hooksPath", env=self.env)
        return done.stdout.strip()

    def test_sets_hooks_path_in_the_local_config(self):
        done = self.run_installer()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.local_hooks_path(), ".githooks")
        self.assertIn("core.hooksPath: unset -> .githooks", done.stdout)

    def test_global_config_is_left_alone(self):
        self.run_installer()
        self.assertEqual(self.global_config.read_text(encoding="utf-8"), "[user]\n\tname = keep\n")

    def test_running_twice_changes_nothing_the_second_time(self):
        self.run_installer()
        config = self.repo / ".git" / "config"
        before = config.read_bytes()
        done = self.run_installer()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(config.read_bytes(), before)
        self.assertIn("nothing changed", done.stdout)

    def test_refuses_a_checkout_without_githooks(self):
        (self.repo / ".githooks").rmdir()
        done = self.run_installer()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("has no .githooks directory", done.stderr)
        self.assertEqual(self.local_hooks_path(), "")

    def test_refuses_a_folder_outside_git(self):
        plain = self.root / "plain"
        plain.mkdir()
        done = subprocess.run(  # nosec B603
            [sys.executable, str(INSTALLER)],
            cwd=plain,
            env=self.env | {"GIT_CEILING_DIRECTORIES": str(self.root)},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not inside a git repository", done.stderr)
