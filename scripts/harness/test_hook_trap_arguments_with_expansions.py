import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
UNQUOTED_DASHES = "$(cat <<'EOF'\n--\nEOF\n)"


class TrapArgumentsWithExpansionsTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)  # nosec B603 B607

    def assert_results(self, cases, expected_code):
        for command, reason in cases:
            with self.subTest(command=command):
                code, message = self.send("Bash", {"command": command}, cwd=str(self.repo))
                self.assertEqual(code, expected_code, message)
                self.assertIn(reason, message)

    def test_unquoted_heredoc_that_shifts_the_arguments_is_denied(self):
        name = self.repo.name
        self.assert_results(
            [
                (f"trap {UNQUOTED_DASHES} 'cd ..' ERR; false; rm -rf {name}/.claude", "trap"),
                (f"trap {UNQUOTED_DASHES} 'rm -rf .claude' EXIT", "trap"),
                (f"trap -- {UNQUOTED_DASHES} 'cd ..' ERR; false; rm -rf {name}/.claude", "trap"),
            ],
            2,
        )

    def test_double_quoted_expansion_that_injects_a_command_is_denied(self):
        name = self.repo.name
        self.assert_results(
            [
                (f'trap "echo $(echo ok); cd .." ERR; false; rm -rf {name}/.claude', "trap"),
                ('trap "$x; rm -rf .claude" EXIT', "trap"),
            ],
            2,
        )

    def test_handler_with_any_expansion_is_denied(self):
        self.assert_results(
            [
                ("trap 'rm -f $tmp' EXIT", "trap"),
                ("trap 'rm -f \"$tmp\"' EXIT", "trap"),
                ("trap 'rm -f ${tmp}' EXIT", "trap"),
                ('trap "echo `date`" EXIT', "trap"),
                ('trap "echo $(date)" EXIT', "trap"),
            ],
            2,
        )

    def test_trap_without_expansion_and_ordinary_dollar_words_stay_allowed(self):
        self.assert_results(
            [
                ("trap 'rm -f tmpfile' EXIT", ""),
                ("trap 'echo done' EXIT", ""),
                ("trap 'echo hi' INT", ""),
                ('echo "$HOME" $(date)', ""),
            ],
            0,
        )
