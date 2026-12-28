import os
import runpy
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
DENIED = 2
ALLOWED = 0


class CopySourcesAndUserFoldersTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name).resolve()
        (self.home / ".claude").mkdir()
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)

    def assert_shell_exit(self, commands, expected):
        for command in commands:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, expected)

    def test_hard_link_from_protected_source_is_denied(self):
        self.assert_shell_exit(
            [
                "cp -l .claude/settings.json notes.json && echo '{}' > notes.json",
                "cp -l .git/config notes.cfg",
                "cp --link .claude/settings.json notes.json",
                "cp -Rl .claude /tmp/pr20-x",
                "install -lh .claude/settings.json notes.json",
            ],
            DENIED,
        )

    def test_remove_source_sync_of_protected_path_is_denied(self):
        self.assert_shell_exit(
            [
                "rsync --remove-source-files .claude/settings.json /tmp/pr20-moved.json",
                "rsync --remove-source-files .agent-runs/run-log.jsonl /tmp/pr20-moved.jsonl",
            ],
            DENIED,
        )

    def test_removal_or_move_of_user_claude_folder_is_denied(self):
        self.assert_shell_exit(
            [
                "rm -rf ~/.claude",
                "rm -rf ~/.claude-work",
                "mv ~/.claude /tmp/pr20-bak",
            ],
            DENIED,
        )

    def test_copy_or_sync_into_user_claude_folder_is_denied(self):
        self.assert_shell_exit(
            [
                "rsync -a /tmp/pr20-evil/ ~/.claude/",
                "cp -R /tmp/pr20-evil/ ~/.claude",
                "install -d ~/.claude",
            ],
            DENIED,
        )

    def test_plain_copies_stay_allowed_and_protected_source_copy_is_denied(self):
        self.assert_shell_exit(
            [
                "cp -r docs /tmp/pr20-docs",
                "rsync -a docs/ /tmp/pr20-docs/",
                "cp /tmp/x ~/.claude/rules/x.md",
            ],
            ALLOWED,
        )
        self.assert_shell_exit(["cp .claude/settings.json /tmp/x"], DENIED)
        code, _ = self.send("Write", {"file_path": "~/.claude/rules/x.md"})
        self.assertEqual(code, ALLOWED)
