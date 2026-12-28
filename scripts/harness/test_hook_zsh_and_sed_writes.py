import runpy
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "hooks"
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]
PROTECTED = "do not edit .claude/settings.json"
GLOB_QUALIFIER = "cannot read shell function or glob qualifier"
DYNAMIC_TARGET = "cannot verify dynamic file target"
SCRIPT_FILE = "cannot verify sed script file"


class ZshAndSedWriteTest(HookGuardTestCase):
    def test_zsh_clobber_redirect_to_protected_file_is_denied(self):
        self.assert_denied(
            [
                ("echo x >! .claude/settings.json", PROTECTED),
                ("echo x >>! .claude/settings.json", PROTECTED),
                ("echo x >&! .claude/settings.json", PROTECTED),
                ("echo x &>! .claude/settings.json", PROTECTED),
                ("echo x &>>! .claude/settings.json", PROTECTED),
            ]
        )

    def test_zsh_clobber_with_fd_digit_to_protected_file_is_denied(self):
        self.assert_denied(
            [
                ("echo x 1>! .claude/settings.json", PROTECTED),
                ("echo x 2>>! .claude/settings.json", PROTECTED),
                ("echo x 1>| .claude/settings.json", PROTECTED),
            ]
        )

    def test_pipe_clobber_redirect_to_protected_file_stays_denied(self):
        self.assert_denied([("echo x >| .claude/settings.json", PROTECTED)])

    def test_zsh_glob_qualifier_running_code_is_denied(self):
        self.assert_denied(
            [
                ("ls -d .claude(e:'echo x > .claude/settings.json':)", GLOB_QUALIFIER),
                ("ls *(e:'echo x > .claude/settings.json':)", GLOB_QUALIFIER),
            ]
        )

    def test_subshell_and_command_substitution_stay_allowed(self):
        for command in ("(cd x && true)", "echo $(date)", "if (true); then echo ok; fi"):
            with self.subTest(command=command):
                self.assertEqual(self.shell(command), (0, ""))

    def test_glued_parenthesis_after_keyword_is_denied(self):
        self.write("time", "")
        self.assert_denied(
            [
                ("time(e:'echo x > .claude/settings.json':) true", GLOB_QUALIFIER),
                ("if(e:'echo x > .claude/settings.json':) true; fi", GLOB_QUALIFIER),
            ]
        )

    def test_subshell_after_blank_and_keyword_bodies_stay_allowed(self):
        for command in ("(cd docs && ls)", "if true; then echo ok; fi"):
            with self.subTest(command=command):
                self.assertEqual(self.shell(command), (0, ""))

    def test_shell_function_definition_keeps_its_denial(self):
        self.assert_denied([("f() { echo hi; }", "cannot read shell function")])

    def test_sed_write_command_to_protected_file_is_denied(self):
        self.assert_denied(
            [
                ("sed -n 'w .claude/settings.json' README.md", PROTECTED),
                ("sed -n 's/a/b/w .claude/settings.json' README.md", PROTECTED),
                ("sed -n -e p -e 'W .claude/settings.json' README.md", PROTECTED),
                ("sed -n 'p; w .claude/settings.json' README.md", PROTECTED),
                ("sed -n '/x/w .claude/settings.json' README.md", PROTECTED),
                ("sed --expression='w .claude/settings.json' README.md", PROTECTED),
            ]
        )

    def test_sed_write_with_dynamic_target_fails_closed(self):
        self.assert_denied([('sed -n "w $HOME/x" README.md', DYNAMIC_TARGET)])

    def test_sed_script_file_fails_closed(self):
        self.assert_denied([("sed -f script.sed README.md", SCRIPT_FILE)])

    def test_read_only_and_in_place_sed_keep_their_results(self):
        self.assertEqual(self.shell("sed -n 1,5p README.md"), (0, ""))
        self.assertEqual(self.shell("sed -n 's/a/b/p' README.md"), (0, ""))
        self.assert_denied([("sed -i 's/a/b/' .claude/settings.json", PROTECTED)])
