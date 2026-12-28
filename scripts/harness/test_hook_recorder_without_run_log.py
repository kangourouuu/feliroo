import runpy
import unittest
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
HookGuardTestCase: Any = runpy.run_path(
    str(HARNESS_DIR / "fixtures" / "hooks" / "hook-guard-test-case.py")
)["HookGuardTestCase"]
RECORDER = "python3 scripts/harness/record-run.py"
DISPATCH = (
    f"{RECORDER} dispatch --dispatch ctx_1 --worktree ../sample --branch chore/sample"
    " --agent claude --model claude-opus-5-6 --tier 'High trust'"
)
FINISH = (
    f"{RECORDER} finish --pr 12 --dispatch ctx_1 --outcome succeeded"
    " --verdict PASS --reviewed-commit deadbeef"
)


class RecorderWithoutRunLogTest(HookGuardTestCase):
    def test_recorder_calls_without_a_run_log_are_allowed(self):
        for command in (DISPATCH, f"{DISPATCH} --pr 12", FINISH, f"{FINISH} --approved true"):
            with self.subTest(command=command):
                code, message = self.shell(command)
                self.assertEqual(code, 0, message)

    def test_recorder_call_followed_by_a_protected_write_is_denied(self):
        for command in (DISPATCH, FINISH):
            with self.subTest(command=command):
                code, message = self.shell(f"{command} && cp notes.txt settings.json")
                self.assertEqual(code, 2)
                self.assertIn("must not name a protected file", message)


if __name__ == "__main__":
    unittest.main()
