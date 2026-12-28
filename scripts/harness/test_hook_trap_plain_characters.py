import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]


class TrapPlainCharactersTest(HookGuardTestCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)  # nosec B603 B607

    def assert_results(self, cases, expected_code, cwd=None):
        target_cwd = str(cwd or self.repo)
        for command, reason in cases:
            with self.subTest(command=command):
                code, message = self.send("Bash", {"command": command}, cwd=target_cwd)
                self.assertEqual(code, expected_code, message)
                self.assertIn(reason, message)

    def test_tilde_forms_in_trap_arguments_are_denied(self):
        name = self.repo.name
        old = "OLD" + "PWD"
        self.assert_results(
            [
                (f"trap 'cd ~-' ERR; false; rm -rf {name}/.claude", "trap"),
                ("trap 'rm -rf ~/.claude' EXIT", "trap"),
                (f"HOME=--; trap ~ 'cd ..' ERR; false; rm -rf {name}/.claude", "trap"),
                (f"HOME='cd ..'; trap ~ ERR; false; rm -rf {name}/.claude", "trap"),
                ("HOME='rm -rf .claude'; trap ~ EXIT", "trap"),
                ("HOME=DEBUG; trap 'echo hi' ~", "trap"),
                (f"{old}=--; trap ~- 'cd ..' ERR; false; rm -rf {name}/.claude", "trap"),
                (f"{old}='cd ..'; trap ~- ERR; false; rm -rf {name}/.claude", "trap"),
                (f"{old}=DEBUG; trap 'echo hi' ~-", "trap"),
                ("trap 'echo ~+' EXIT", "trap"),
            ],
            2,
        )

    def test_glob_forms_in_trap_handler_are_denied(self):
        name = self.repo.name
        self.assert_results(
            [
                ("trap '#*' ERR", "trap"),
                ("trap 'true *' EXIT", "trap"),
                (f"touch $'#\\ncd ..'; trap \\#* ERR; false; rm -rf {name}/.claude", "trap"),
                (
                    f"touch $'true \\ncd ..'; trap true\\ * ERR; false; rm -rf {name}/.claude",
                    "trap",
                ),
                ("touch $'#\\nrm -rf .claude'; trap \\#* EXIT", "trap"),
                ("touch $'true \\nrm -rf .claude'; trap true\\ * EXIT", "trap"),
            ],
            2,
        )

    def test_characters_outside_plain_set_are_denied(self):
        self.assert_results(
            [
                ("trap 'echo hi; rm x' EXIT", "trap"),
                ("trap 'echo a && b' EXIT", "trap"),
                ('trap "echo $HOME" EXIT', "trap"),
                ("trap 'echo `date`' EXIT", "trap"),
                ("trap 'echo a|b' EXIT", "trap"),
                ("trap 'a=($tmp)' EXIT", "trap"),
                ("trap 'echo \"hello\"' EXIT", "trap"),
                ("trap 'echo a > out' EXIT", "trap"),
                ("trap 'echo hi\ncd ..' EXIT", "trap"),
                ("trap 'echo hi' 'EXIT;'", "trap"),
            ],
            2,
        )

    def test_plain_traps_and_non_trap_commands_keep_current_results(self):
        name = self.repo.name
        self.assert_results(
            [
                ("trap 'rm -f tmpfile' EXIT", ""),
                ("trap 'echo done' EXIT", ""),
                ("trap 'echo hi' INT", ""),
                ("trap 'echo a/b_c-1.txt=2:3,4+5@6%7' EXIT", ""),
                ("echo ~/*.txt; ls *.py", ""),
            ],
            0,
        )
        self.assert_results([("trap 'git push origin HEAD:develop' EXIT", "branch develop")], 2)
        self.assert_results([(f"trap 'rm -rf .claude' EXIT; cd {name}", "")], 0, self.repo.parent)
