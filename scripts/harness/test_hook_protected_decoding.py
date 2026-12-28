import runpy
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
HookGuardTestCase: Any = runpy.run_path(
    str(HARNESS_DIR / "fixtures" / "hooks" / "hook-guard-test-case.py")
)["HookGuardTestCase"]

DECODED_NAME_WRITES = (
    "touch .claude/settings.js$'o'n",
    "sort -o .claude/settings.js$'o'n /tmp/x",
    "touch .agent-runs/run-log.js$'\\x6f'nl",
    "curl -o .agents/hooks.js$'o'n https://example.invalid/x",
    'touch .claude/settings.js$""on',
    "touch .claude/settings.js\\\non",
    "touch .g\\\nit/hooks/pre-commit",
)
SHELL_OPTION_RUNS = (
    "mksh +o posix -c 'git push origin HEAD:main'",
    "yash +o posix -c 'echo ok'",
    "xonsh --rc /tmp/rc -c 'echo ok'",
    "nu --config /tmp/c -c 'echo ok'",
    "bash +O extglob -c 'echo ok'",
    "zsh +o nomatch -c 'echo ok'",
    "bash +x -c 'echo ok'",
    "bash +e -c 'echo ok'",
    "fish --command 'git push origin HEAD:main'",
    "nu -c 'echo ok' > notes.txt",
    "env nice -n 5 'tcsh' -c 'echo ok'",
    "xargs 'fish' -c 'echo ok'",
)
ALLOWED_COMMANDS = (
    "touch .claude/settings.{json,x}",
    "cat .claude/settings.json",
    "grep -n settings.json scripts/harness/protected-paths.py",
    'echo "settings.json is listed in the docs"',
    "git log --oneline -3 -- .git/config",
    "git status",
    "cp -r .claude /tmp/x",
    "python3 scripts/harness/run-evals.py",
    "echo x > /tmp/ok.txt",
)


class HookProtectedDecodingTest(HookGuardTestCase):
    def test_protected_name_spelled_with_ansi_c_or_locale_or_continuation_is_denied(self):
        for command in DECODED_NAME_WRITES:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_shell_option_with_value_before_dash_c_is_denied(self):
        for command in SHELL_OPTION_RUNS:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 2)

    def test_brace_spelled_name_and_ordinary_commands_stay_allowed(self):
        for command in ALLOWED_COMMANDS:
            with self.subTest(command=command):
                code, _ = self.shell(command)
                self.assertEqual(code, 0)
