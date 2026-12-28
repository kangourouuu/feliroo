import runpy
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
DENIED = 2
ALLOWED = 0
GLOB_CASES = [
    "echo '{}' > .claude/settings.js*",
    "echo '{}' > .claude/settings.[j]son",
    "echo x >> .agent-runs/run-log.json?",
    "echo x > .gi?/config",
    "cp /tmp/x .claude/settings.js*",
    "tee .claude/settings.js* < /tmp/x",
    "truncate -s0 .claude/settings.js*",
    "install /tmp/x .claude/settings.js*",
    "dd if=/tmp/x of=.claude/settings.js*",
    "git config -f .claude/settings.js* a.b c",
    "sh -c 'echo x > .claude/settings.js*'",
]
GIT_CASES = [
    "git rm -q .claude/settings.json",
    "git checkout f0db9dd -- .claude/settings.json",
    "git diff --output=.claude/settings.json HEAD~1",
    "git diff --output .agent-runs/run-log.jsonl HEAD~1",
    "git restore --source HEAD~5 .claude/settings.json",
    "git archive HEAD -o .claude/settings.json",
    "git format-patch -o .git/hooks HEAD~1",
]
ALLOWED_CASES = [
    "echo '*' > notes.txt",
    "ls .claude/*.json",
    "git status",
    "git log -- .claude/settings.json",
    "git show HEAD:.claude/settings.json",
    "git diff HEAD -- README.md",
    "git diff --output=/tmp/x.diff HEAD~1",
]


class GlobAndGitPathTest(HookGuardTestCase):
    def assert_exit_codes(self, commands, expected):
        for command in commands:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, expected)

    def test_glob_characters_in_write_targets_are_denied(self):
        self.assert_exit_codes(GLOB_CASES, DENIED)

    def test_git_subcommands_rewriting_protected_paths_are_denied(self):
        self.assert_exit_codes(GIT_CASES, DENIED)

    def test_quoted_glob_and_read_only_forms_stay_allowed(self):
        self.assert_exit_codes(ALLOWED_CASES, ALLOWED)
