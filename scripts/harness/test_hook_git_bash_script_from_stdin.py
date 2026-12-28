import runpy
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
PUSH = "'git push origin HEAD:develop'"


class GitBashScriptFromStdinTest(HookGuardTestCase):
    def send_on(self, platform, command, cwd=None):
        with mock.patch("sys.platform", platform):
            return self.send("Bash", {"command": command}, cwd=str(cwd or self.repo))

    def assert_denied_on_windows(self, cases, cwd=None):
        for command, reason in cases:
            with self.subTest(command=command):
                code, message = self.send_on("win32", command, cwd)
                self.assertEqual(code, 2)
                self.assertIn(reason, message)

    def assert_allowed_on(self, platform, commands):
        for command in commands:
            with self.subTest(platform=platform, command=command):
                self.assertEqual(self.send_on(platform, command), (0, ""))

    def test_shell_script_named_from_a_device_folder_is_read(self):
        self.assert_denied_on_windows(
            [
                (f"cd /dev && bash stdin <<< {PUSH}", "branch develop"),
                (f"cd /dev && bash ./stdin <<< {PUSH}", "branch develop"),
                (f"cd / && bash dev/stdin <<< {PUSH}", "branch develop"),
                (f"cd /dev/fd && bash ../stdin <<< {PUSH}", "branch develop"),
                (f"cd /dev/fd && sh 0 <<< {PUSH}", "branch develop"),
                (f"cd /proc && sh self/fd/0 <<< {PUSH}", "branch develop"),
                (f"cd /dev && source ./stdin <<< {PUSH}", "branch develop"),
                (f"cd /dev && bash /proc/self/cwd/stdin <<< {PUSH}", "through /proc or /dev"),
            ]
        )

    def test_script_that_the_guard_cannot_read_is_denied(self):
        self.assert_denied_on_windows(
            [
                (f"cd /dev && echo {PUSH} | bash stdin", "piped or missing stdin"),
                (f"cd /dev/fd && bash 3 3<<< {PUSH}", "/dev/fd/3"),
                ("cd /dev && echo 'print(1)' | python3 stdin", "piped or missing stdin"),
                ("cd /dev && echo 'BEGIN { }' | awk -f stdin", "piped or missing stdin"),
            ]
        )

    def test_script_named_from_or_above_the_drive_root_is_read(self):
        self.assert_denied_on_windows([(f"bash dev/stdin <<< {PUSH}", "branch develop")], "/")
        self.assert_denied_on_windows(
            [(f"bash ../../../../dev/stdin <<< {PUSH}", "branch develop")],
            "C:/Users/user/feliroo",
        )

    def test_harmless_scripts_stay_allowed(self):
        self.assert_allowed_on(
            "win32",
            [
                "cd /dev && bash stdin <<< 'echo ok'",
                f"bash stdin <<< {PUSH}",
                f"bash dev/stdin <<< {PUSH}",
                f"cd /opt && bash run.sh <<< {PUSH}",
            ],
        )

    def test_relative_script_names_are_read_as_before_off_windows(self):
        self.assert_allowed_on(
            "darwin",
            [f'cd "$FOLDER" && bash stdin <<< {PUSH}', f"cd /opt && bash dev/stdin <<< {PUSH}"],
        )
