import json
import runpy
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
BYPASSES = json.loads((FIXTURES / "bypass-cases.json").read_text(encoding="utf-8"))
DENIED = 2
ALLOWED = 0
TILDE_CASES = [
    "echo x > ~+/.git/config",
    "echo x > ~+/.agent-runs/run-log.jsonl",
    "cp /tmp/x ~+/.agents/hooks.json",
    "rm -f ~+/.agent-runs/run-log.jsonl",
    "cd ~+/.git && cp /tmp/x hooks/pre-commit",
    "cd .claude && echo x > ~-/.git/config",
    "echo x > ~0/.git/config",
]
FOLDER_CASES = [
    "git checkout HEAD~1 -- .claude",
    "git restore --source HEAD~1 .claude",
    "git -C .claude checkout HEAD~1 -- .",
    "git rm -rq .claude",
    "git clean -fdX .agent-runs",
]
PATHSPEC_CASES = [
    "git rm -q ':(top).claude/settings.json'",
    "git checkout HEAD~1 -- ':(literal).claude/settings.json'",
    "git rm -q ':(icase).CLAUDE/settings.json'",
]
OUTPUT_CASES = [
    "git show --output=.git/hooks/pre-commit HEAD:README.md",
    "git log -1 --output=.git/config",
    "git log -1 --output=.agent-runs/run-log.jsonl",
    "git log -1 --output=.agents/hooks.json",
    "git show --output=.claude/settings.json HEAD",
]
ALLOWED_CASES = [
    "echo x > ./notes.txt",
    "git status",
    "git log -- .claude/settings.json",
    "git show HEAD:README.md",
    "git diff HEAD -- README.md",
    "git add .",
    "git diff --output=/tmp/x.diff HEAD~1",
    "git log -1 --output=/tmp/x.log",
    "cd ~ && ls",
]
COMMIT_CASE = "git commit -m x -- README.md"
COMMIT_REASON = "stage files with git add"


class TildeAndGitRewriteTest(HookGuardTestCase):
    def assert_exit_codes(self, commands, expected):
        for command in commands:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, expected)

    def test_tilde_plus_minus_and_digit_targets_are_denied(self):
        self.assert_exit_codes(TILDE_CASES, DENIED)

    def test_git_folder_arguments_containing_protected_entries_are_denied(self):
        self.assert_exit_codes(FOLDER_CASES, DENIED)

    def test_git_pathspec_magic_arguments_are_denied(self):
        self.assert_exit_codes(PATHSPEC_CASES, DENIED)

    def test_output_option_on_read_only_git_to_protected_path_is_denied(self):
        self.assert_exit_codes(OUTPUT_CASES, DENIED)

    def test_regression_forms_keep_working(self):
        self.assert_exit_codes(ALLOWED_CASES, ALLOWED)
        code, message = self.shell(COMMIT_CASE)
        self.assertEqual(code, DENIED)
        self.assertIn(COMMIT_REASON, message)

    def test_oldpwd_and_home_overrides_invalidate_directory_state(self):
        self.assert_denied(BYPASSES["oldpwd and home overrides in directory tracking"])

    def test_git_difftool_extcmd_and_ext_protocol_are_denied(self):
        self.assert_denied(BYPASSES["git difftool extcmd and ext protocol"])
