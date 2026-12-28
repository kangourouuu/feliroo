import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]


def blank_line_heredoc(body):
    return f"\"$(cat <<'EOF'\n{body}\n\nEOF\n)\""


class TrapSignalsHiddenByHeredocsAndGlobsTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)  # nosec B603 B607

    def assert_results(self, cases, expected_code):
        for command, reason in cases:
            with self.subTest(command=command):
                code, message = self.send("Bash", {"command": command}, cwd=str(self.repo))
                self.assertEqual(code, expected_code, message)
                self.assertIn(reason, message)

    def test_double_dash_from_a_heredoc_with_a_blank_line_is_denied(self):
        name = self.repo.name
        dashes = blank_line_heredoc("--")
        self.assert_results(
            [
                (f"trap {dashes} 'cd ..' ERR; false; rm -rf {name}/.claude", "trap"),
                (f"trap {dashes} 'rm -rf .claude' EXIT", ".claude"),
            ],
            2,
        )

    def test_debug_signal_from_a_heredoc_with_a_blank_line_is_denied(self):
        self.assert_results(
            [
                (f"trap 'echo hi' {blank_line_heredoc('DEBUG')}", "trap"),
                (f"trap 'echo hi' {blank_line_heredoc('SIGDEBUG')}", "trap"),
            ],
            2,
        )

    def test_glob_that_can_match_debug_is_denied(self):
        self.assert_results(
            [
                ("trap 'echo hi' DEBU?", "trap"),
                ("trap 'echo hi' DEB*", "trap"),
                ("trap 'echo hi' DEBU[G]", "trap"),
            ],
            2,
        )

    def test_benign_heredoc_with_a_blank_line_stays_allowed(self):
        self.assert_results(
            [
                (f"echo {blank_line_heredoc('hello')}", ""),
                (f"trap {blank_line_heredoc('echo done')} EXIT", ""),
            ],
            0,
        )
