import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]


class GitCleanTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)  # nosec B603 B607

    def assert_codes(self, commands, expected_code):
        for command in commands:
            with self.subTest(command=command):
                code, message = self.send("Bash", {"command": command})
                self.assertEqual(code, expected_code, message)

    def test_clean_with_force_or_ignored_files_is_denied(self):
        self.assert_codes(["git clean -fdx", "git clean -fd", "git clean -x -f", "git clean -x"], 2)

    def test_dry_run_mixed_with_force_or_interactive_is_denied(self):
        self.assert_codes(
            ["git clean -nf", "git clean -n -i", "git clean --dry-run --interactive"], 2
        )

    def test_clean_without_flags_is_denied(self):
        self.assert_codes(["git clean"], 2)

    def test_dry_run_flag_after_double_dash_is_denied(self):
        self.assert_codes(["git clean -- -n"], 2)

    def test_clean_with_config_override_is_denied(self):
        self.assert_codes(
            [
                "git -c clean.requireForce=false clean -d",
                (
                    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=clean.requireForce "
                    "GIT_CONFIG_VALUE_0=false git clean -d"
                ),
            ],
            2,
        )

    def test_dry_run_is_allowed(self):
        self.assert_codes(["git clean -n", "git clean --dry-run", "git clean -nd"], 0)

    def test_git_status_is_allowed(self):
        self.assert_codes(["git status"], 0)
