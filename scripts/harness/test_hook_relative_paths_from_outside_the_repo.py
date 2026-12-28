import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]


class RelativePathsFromOutsideTheRepoTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)  # nosec B603 B607

    def run_from(self, cwd, command):
        return self.send("Bash", {"command": command}, cwd=str(cwd))

    def assert_results(self, cwd, cases, expected_code):
        for command, reason in cases:
            with self.subTest(command=command):
                code, message = self.run_from(cwd, command)
                self.assertEqual(code, expected_code, message)
                self.assertIn(reason, message)

    def test_protected_paths_named_from_the_parent_folder_are_denied(self):
        name = self.repo.name
        self.assert_results(
            self.repo.parent,
            [
                (f"rm -rf {name}/.claude", "agents do not edit .claude/settings.json"),
                (f"rm -rf ./{name}/.claude", "agents do not edit .claude/settings.json"),
                (
                    f"rm {name}/.agent-runs/run-log.jsonl",
                    "agents do not edit .agent-runs/run-log.jsonl",
                ),
            ],
            2,
        )

    def test_trap_that_changes_directory_is_denied(self):
        name = self.repo.name
        self.assert_results(
            self.repo,
            [
                ("trap 'cd ..' DEBUG", "trap"),
                (f"trap 'cd ..' DEBUG; rm -rf {name}/.claude", "trap"),
                (f"trap 'cd ..' ERR; false; rm -rf {name}/.claude", "trap"),
                ("trap 'pushd ..' ERR", "trap"),
                ("trap 'popd' EXIT", "trap"),
                ("trap -- 'cd ..' ERR", "trap"),
                ("trap 'builtin cd ..' INT", "trap"),
                ("trap 'true && cd ..' TERM", "trap"),
            ],
            2,
        )

    def test_trap_on_the_debug_signal_is_denied(self):
        self.assert_results(
            self.repo,
            [
                ("trap 'echo hi' DEBUG", "trap"),
                ("trap 'echo hi' debug", "trap"),
                ("trap 'echo hi' SIGDEBUG", "trap"),
                ("trap -- 'echo hi' EXIT DEBUG", "trap"),
                ("trap 'echo hi' \"$SIGNAL\"", "trap"),
            ],
            2,
        )

    def test_unprotected_and_ordinary_commands_stay_allowed(self):
        self.assert_results(
            self.repo,
            [
                ("rm -rf ../scratch-dir", ""),
                ("rm -rf build/out", ""),
                ("./script.sh", ""),
                ("bash script.sh", ""),
                ("git -C . status", ""),
                ("trap 'echo done' EXIT", ""),
                ("trap -- 'echo done' INT TERM", ""),
            ],
            0,
        )
        self.assertEqual(self.run_from(self.repo.parent, "rm -rf scratch-dir"), (0, ""))
