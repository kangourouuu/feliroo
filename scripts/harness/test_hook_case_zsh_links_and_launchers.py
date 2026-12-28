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


class CaseZshLinksAndLaunchersTest(HookGuardTestCase):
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

    def test_case_variant_repository_root_write_is_denied(self):
        for name in {self.repo.name.upper(), self.repo.name.capitalize()}:
            root = self.repo.parent / name
            for file_path in (
                f"{root}/.git/config",
                f"{root}/.agent-runs/run-log.jsonl",
                f"{root}/.agents/hooks.json",
            ):
                with self.subTest(file_path=file_path):
                    code, _ = self.send("Write", {"file_path": file_path})
                    self.assertEqual(code, DENIED)
            with self.subTest(command=f"rm -rf {root.as_posix()}"):
                code, _ = self.shell(f"rm -rf {root.as_posix()}")
                self.assertEqual(code, DENIED)

    def test_lowercase_repository_root_removal_is_still_denied(self):
        self.assert_shell_exit([f"rm -rf {self.repo.as_posix()}"], DENIED)

    def test_zsh_named_directory_write_is_denied(self):
        root = self.repo
        self.assert_shell_exit(
            [
                f"g={root}/.git; echo x > ~g/config",
                f"c={root}/.claude; echo '{{}}' > ~c/settings.json",
                f"r={root}/.agent-runs; echo x >> ~r/run-log.jsonl",
                f"hash -d a={root}/.agents; echo x > ~a/hooks.json",
                f"h={root}; rm -rf ~h",
                f"g={root}/.git; cd ~g && echo x > config",
            ],
            DENIED,
        )

    def test_symbolic_link_copy_from_protected_source_is_denied(self):
        root = self.repo
        self.assert_shell_exit(
            [
                f"cp -s {root}/.claude/settings.json /tmp/pr20-x && echo '{{}}' > /tmp/pr20-x",
                "cp -s .git/config /tmp/pr20-g; echo x >> /tmp/pr20-g",
                "cp -s .agent-runs/run-log.jsonl /tmp/pr20-r && echo x > /tmp/pr20-r",
                "cp -s ~/.claude/settings.json /tmp/pr20-u && echo '{}' > /tmp/pr20-u",
                "cp -sR .claude /tmp/pr20-c && echo '{}' > /tmp/pr20-c/settings.json",
                "cp --symbolic-link .claude/settings.json /tmp/pr20-l",
            ],
            DENIED,
        )

    def test_symlink_to_folder_holding_user_claude_is_denied(self):
        root = self.repo
        self.assert_shell_exit(
            [
                "ln -s ~ /tmp/pr20-h && mv /tmp/pr20-h/.claude /tmp/pr20-gone",
                "ln -s ~ /tmp/pr20-h && rm -rf /tmp/pr20-h/.claude",
                "ln -s ~ /tmp/pr20-h && cp -R /tmp/pr20-evil/ /tmp/pr20-h/.claude",
                f"ln -s {root}/.claude/settings.json /tmp/pr20-s && echo '{{}}' > /tmp/pr20-s",
                f"ln {root}/.git/config /tmp/pr20-g && echo x >> /tmp/pr20-g",
                "ln -s ~ && mv ./~/.claude /tmp/pr20-gone",
            ],
            DENIED,
        )

    def test_arch_and_sandbox_exec_launchers_parse_inner_shell(self):
        self.assert_shell_exit(
            [
                "arch -arm64 sh -c 'echo x > .claude/settings.json'",
                "arch -x86_64 sh -c 'echo x > .claude/settings.json'",
                "sandbox-exec -p '(version 1)(allow default)' sh -c 'echo x > .claude/settings.json'",
                "gtimeout 5 sh -c 'echo x > .claude/settings.json'",
                "doas sh -c 'echo x > .claude/settings.json'",
                "busybox sh -c 'echo x > .claude/settings.json'",
                "unbuffer sh -c 'echo x > .claude/settings.json'",
                "chronic sh -c 'echo x > .claude/settings.json'",
            ],
            DENIED,
        )

    def test_regression_forms_keep_working(self):
        self.assert_shell_exit(
            [
                "cp -r .claude /tmp/x",
                "cp -r docs /tmp/pr20-docs",
                "rsync -a docs/ /tmp/pr20-docs/",
                "cp /tmp/x ~/.claude/rules/x.md",
                "echo x > /tmp/ok.txt",
                "cd ~/ && echo x > ./notes.txt",
            ],
            ALLOWED,
        )
        self.assert_shell_exit(
            [
                "cp .claude/settings.json /tmp/x",
                "nice -n 5 sh -c 'echo ok'",
                "arch -arm64 sh -c 'echo ok > notes.txt'",
            ],
            DENIED,
        )
        code, _ = self.send("Write", {"file_path": f"{self.home}/.claude/rules/x.md"})
        self.assertEqual(code, ALLOWED)

    def test_existing_denials_keep_working(self):
        self.assert_shell_exit(
            [
                "git commit -m x -- README.md",
                "cp -l .claude/settings.json notes.json && echo '{}' > notes.json",
            ],
            DENIED,
        )
