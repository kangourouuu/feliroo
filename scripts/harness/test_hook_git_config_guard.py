import runpy
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
HookGuardTestCase: Any = runpy.run_path(
    str(HARNESS_DIR / "fixtures" / "hooks" / "hook-guard-test-case.py")
)["HookGuardTestCase"]
HOOKS_PATH_REASON = "agents do not change git config core.hooksPath"


class GitConfigHooksPathGuardTest(HookGuardTestCase):
    def test_agents_cannot_change_core_hooks_path(self):
        self.assert_denied(
            [
                ("git config core.hooksPath .githooks", HOOKS_PATH_REASON),
                ("git config --local core.hooksPath /tmp/elsewhere", HOOKS_PATH_REASON),
                ("git config --unset core.hooksPath", HOOKS_PATH_REASON),
            ]
        )

    def test_other_git_config_writes_are_still_allowed(self):
        self.assertEqual(self.shell("git config user.name x"), (0, ""))
