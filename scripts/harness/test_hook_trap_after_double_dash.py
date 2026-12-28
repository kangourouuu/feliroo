import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]


class TrapAfterDoubleDashTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)  # nosec B603 B607

    def assert_results(self, cases, expected_code):
        for command, reason in cases:
            with self.subTest(command=command):
                code, message = self.send("Bash", {"command": command})
                self.assertEqual(code, expected_code, message)
                self.assertIn(reason, message)

    def test_trap_handler_after_double_dash_is_checked(self):
        parent, name = self.repo.parent, self.repo.name
        self.assert_results(
            [
                ("trap -- 'rm -rf .claude' EXIT", ".claude"),
                (f"trap -- 'HOME={parent}' DEBUG; rm -rf ~/{name}", "trap"),
                ("trap -- '. h.sh' EXIT", "source"),
            ],
            2,
        )

    def test_harmless_trap_after_double_dash_stays_allowed(self):
        self.assert_results([("trap -- 'echo done' EXIT", "")], 0)
