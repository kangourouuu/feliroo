import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]

BUILD_TOOL_ARGS = {
    "make": "-C scripts/harness",
    "gmake": "-C scripts/harness",
    "tar": "-xf x.tar",
    "gtar": "-xf x.tar",
    "bsdtar": "-C scripts/harness -xf x.tar",
}
LAUNCHER_PREFIXES = [
    "stdbuf -o0",
    "echo x.tar | xargs",
    "env",
    "nohup",
    "script -q /dev/null",
    "uv run",
    "npx",
]


class BuildToolGuardTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)  # nosec B603 B607

    def assert_codes(self, commands, expected_code):
        for command in commands:
            with self.subTest(command=command):
                code, message = self.send("Bash", {"command": command})
                self.assertEqual(code, expected_code, message)

    def test_direct_tar_and_make_are_denied(self):
        self.assert_codes(
            [
                "tar -C /tmp/x -xf x.tar",
                "tar -xf x.tar",
                "tar -cf out.tar src",
                "make -C scripts/harness",
                "make",
                "make -C /tmp/x",
                "tar --directory=/tmp/x -xf x.tar",
                "bsdtar -C scripts/harness -xf x.tar",
                "gtar -xf x.tar",
                "gmake",
            ],
            2,
        )

    def test_build_tools_through_launchers_are_denied(self):
        self.assert_codes(
            [
                f"{prefix} {name} {args}"
                for prefix in LAUNCHER_PREFIXES
                for name, args in BUILD_TOOL_ARGS.items()
            ],
            2,
        )

    def test_unrelated_commands_and_quoted_tool_names_are_allowed(self):
        self.assert_codes(["git status", "ls", "echo make"], 0)
