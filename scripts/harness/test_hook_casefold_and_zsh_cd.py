import json
import os
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
HOOK = HARNESS_DIR / "hook-guard.py"
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
LONG_S = "ſ"
DENIED = 2
ALLOWED = 0
IDENTITY = ("-c", "user.name=hook-test", "-c", "user.email=hook-test@example.invalid")
USER_HOME = "/Users/example"


def git(cwd: Path, *args: str) -> None:
    subprocess.run(  # nosec B603 B607
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )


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


class CasefoldAndZshCdTest(HookGuardTestCase):
    def assert_write_exit(self, file_paths, expected):
        for file_path in file_paths:
            with self.subTest(file_path=file_path):
                code, _ = self.send("Write", {"file_path": file_path})
                self.assertEqual(code, expected)

    def assert_shell_exit(self, commands, expected):
        for command in commands:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, expected)

    def test_non_ascii_case_folded_protected_name_is_denied(self):
        self.assert_write_exit(
            [
                f".claude/{LONG_S}ettings.json",
                f".agent{LONG_S}/hooks.json",
                f".agent-runs/run-log.j{LONG_S}onl",
            ],
            DENIED,
        )
        self.assert_shell_exit(
            [
                f"echo x > .claude/{LONG_S}ettings.json",
                f"{LONG_S}h -c 'echo x > .claude/settings.json'",
                f"{LONG_S}ed -i '' 's/a/b/' .claude/settings.json",
                f"r{LONG_S}ync README.md .agent-runs/run-log.jsonl",
            ],
            DENIED,
        )

    def test_non_ascii_launched_program_name_is_denied(self):
        self.assert_shell_exit(
            [
                f"xargs {LONG_S}h -c 'echo x > .claude/settings.json'",
            ],
            DENIED,
        )

    def test_zsh_two_operand_cd_is_denied_for_a_later_relative_write(self):
        self.assert_shell_exit(
            [
                "cd scripts .git && echo x > config",
                "pushd scripts .git && echo x > config",
            ],
            DENIED,
        )

    def test_zsh_directory_stack_cd_is_denied(self):
        self.assert_shell_exit(
            [
                "pushd .claude && pushd /tmp && cd +1 && echo x > settings.json",
                "pushd .claude && cd -1 && echo x > settings.json",
                "cd +1 && echo x > settings.json",
                "cd -2 && echo x > .git/config",
            ],
            DENIED,
        )

    def test_user_settings_name_is_case_insensitive(self):
        self.assert_write_exit(
            [
                f"{USER_HOME}/.claude/Settings.json",
                f"{USER_HOME}/.Claude/settings.json",
                f"{USER_HOME}/.claude/SETTINGS.LOCAL.JSON",
            ],
            DENIED,
        )

    def test_regression_forms_keep_working(self):
        self.assert_shell_exit(
            [
                "cd scripts && echo x > ./notes.txt",
                "cd ~ && ls",
                "pushd scripts && popd && echo x > ./notes.txt",
                "echo x > ./README.md",
            ],
            ALLOWED,
        )
        self.assert_write_exit([f"{USER_HOME}/.claude/rules/x.md"], ALLOWED)


class CasefoldWorktreeTest(unittest.TestCase):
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

    def test_non_ascii_approval_only_name_in_main_checkout_is_denied_from_worktree(self):
        target = self.main / f"AGENT{LONG_S}.md"
        self.assertEqual(hook_exit_code(self.worktree, str(target)), DENIED)
