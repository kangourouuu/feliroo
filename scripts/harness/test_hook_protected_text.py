import runpy
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
HookGuardTestCase: Any = runpy.run_path(
    str(HARNESS_DIR / "fixtures" / "hooks" / "hook-guard-test-case.py")
)["HookGuardTestCase"]

RECORDER_CALL = "python3 scripts/harness/record-run.py finish --run-log .agent-runs/run-log.jsonl"
PROTECTED_NAME_WRITES = (
    "rsync -e 'sh -c \"echo x > .claude/settings.json\"' README.md localhost:/tmp/x",
    "ssh -o 'ProxyCommand=sh -c \"echo x > .claude/settings.json\"' host true",
    "git bisect run sh -c 'echo x > .claude/settings.json'",
    "git filter-branch --tree-filter 'echo x > .claude/settings.json' HEAD",
    "tcsh -c 'echo x > .claude/settings.json'",
    "taskpolicy -c utility sh -c 'echo x > .claude/settings.json'",
    "ln -s ~/.claude/rules /tmp/pr20-r8/l && echo '{}' > /tmp/pr20-r8/l/../settings.json",
    "python3 -m json.tool /tmp/x.json .claude/settings.json",
    "g=.git; echo x > $g/config",
    "cp -s .claude/settings.json /tmp/pr20-r8/x && echo '{}' > /tmp/pr20-r8/x",
    "sed -i '' 's/a/b/' .agent-runs/run-log.jsonl",
    "arch -arm64 sh -c 'echo x > .claude/settings.json'",
    "git commit -m x -- README.md",
)
QUOTED_OR_CASED_NAME_WRITES = (
    "cp /tmp/x 'settings.json'",
    'cp /tmp/x "hooks.json"',
    "cp /tmp/x SETTINGS.JSON",
    "cp /tmp/x .git",
)
SHELL_STRING_RUNS = (
    "watch sh -c 'echo x'",
    "xargs sh -c 'echo x'",
    "git bisect run sh -c 'echo x'",
    "tcsh -c 'echo x'",
    "taskpolicy -c utility sh -c 'echo x'",
    "bash -lc 'echo x'",
    "/bin/zsh -c 'echo x'",
    "fish -c 'echo x'",
    "arch -arm64 dash -ic 'echo x'",
)
RUNS_PROGRAM_THROUGH_READ_ONLY_TOOL = (
    "rg --pre 'sh -c \"echo x > .claude/settings.json\"' x README.md",
    "rg --pre 'sh -c \"echo x\"' x README.md",
)
READ_ONLY_NAMING_PROTECTED_TOKENS = (
    "cat .claude/settings.json",
    "grep -n settings.json scripts/harness/protected-paths.py",
    "git log --oneline -3 -- .git/config",
    "git status",
    "grep -n 'sh -c' README.md",
    "head -n 3 .agent-runs/run-log.jsonl",
    "echo settings.json",
)
ORDINARY_WRITES_AND_COPIES = (
    "cp -r .claude /tmp/x",
    "cp -r docs /tmp/pr20-docs",
    "python3 scripts/harness/run-evals.py",
    "echo x > /tmp/ok.txt",
    "echo x > .gitignore",
    "echo x > .github/notes.md",
)


QUOTE_SPLIT_PROTECTED_WRITES = (
    "sort -o .claude/settings.js''on /tmp/x",
    "touch .agent-runs/run-log.js''onl",
    r"sort -o .claude/settings.js\on /tmp/x",
    "patch .agents/hoo''ks.json /tmp/p.diff",
    "touch .g''it/hooks/pre-commit",
    "curl -o .claude/settings.js''on https://example.invalid/x",
)
QUOTED_SHELL_NAME_RUNS = (
    "'tcsh' -c 'git push origin HEAD:main'",
    "\"fish\" -c 'git config core.hooksPath /tmp/h'",
    "'csh' -c 'git remote set-url origin x'",
    "s''h -c 'echo ok'",
    "\"sh\" -c 'echo ok' > notes.txt",
)
SHELL_OPTION_BEFORE_DASH_C_RUNS = (
    "bash +x -c 'echo ok'",
    "bash +e -c 'echo ok'",
    "env nice -n 5 'tcsh' -c 'echo ok'",
    "xargs 'fish' -c 'echo ok'",
)
LONG_COMMAND_AND_OTHER_SHELL_RUNS = (
    "fish --command 'git push origin HEAD:main'",
    "nu -c 'echo ok' > notes.txt",
    "xonsh -c 'echo ok'",
    "mksh -c 'echo ok'",
    "yash -c 'echo ok'",
)
READ_ONLY_QUOTED_NAMING_PROTECTED_TOKENS = (
    'echo "settings.json is listed in the docs"',
    "git log --oneline -3 -- .git/config",
)


class HookProtectedTextTest(HookGuardTestCase):
    def test_bash_write_naming_protected_file_is_denied(self):
        for command in PROTECTED_NAME_WRITES:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_bash_write_naming_protected_token_in_quotes_or_other_case_is_denied(self):
        for command in QUOTED_OR_CASED_NAME_WRITES:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_shell_dash_c_is_denied(self):
        for command in SHELL_STRING_RUNS:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_read_only_search_that_runs_a_program_is_denied(self):
        for command in RUNS_PROGRAM_THROUGH_READ_ONLY_TOOL:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_read_only_command_naming_protected_token_is_allowed(self):
        for command in READ_ONLY_NAMING_PROTECTED_TOKENS:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 0)

    def test_ordinary_writes_and_copies_stay_allowed(self):
        for command in ORDINARY_WRITES_AND_COPIES:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 0)

    def test_write_tool_to_user_rules_file_stays_allowed(self):
        path = str(Path.home() / ".claude" / "rules" / "x.md")
        code, _ = self.send("Write", {"file_path": path})
        self.assertEqual(code, 0)

    def test_run_recorder_call_naming_run_log_is_allowed(self):
        code, _ = self.shell(RECORDER_CALL)
        self.assertEqual(code, 0)

    def test_run_recorder_call_that_also_names_another_protected_file_is_denied(self):
        for command in (
            f"{RECORDER_CALL} && cp /tmp/x settings.json",
            f"{RECORDER_CALL} && cp /tmp/x hooks.json",
        ):
            with self.subTest(command=command):
                code, message = self.shell(command)
                self.assertEqual(code, 2)
                self.assertIn("must not name a protected file", message)

    def test_quoted_characters_inside_protected_name_are_denied(self):
        for command in QUOTE_SPLIT_PROTECTED_WRITES:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_quoted_shell_name_with_dash_c_is_denied(self):
        for command in QUOTED_SHELL_NAME_RUNS:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_shell_option_before_dash_c_is_denied(self):
        for command in SHELL_OPTION_BEFORE_DASH_C_RUNS:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_long_command_option_and_more_shell_names_are_denied(self):
        for command in LONG_COMMAND_AND_OTHER_SHELL_RUNS:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_read_only_quoted_echo_and_git_log_naming_protected_names_stay_allowed(self):
        for command in READ_ONLY_QUOTED_NAMING_PROTECTED_TOKENS:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 0)
