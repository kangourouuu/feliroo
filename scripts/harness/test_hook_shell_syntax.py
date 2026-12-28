import json
import runpy
import sys
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
BYPASSES = json.loads((FIXTURES / "bypass-cases.json").read_text(encoding="utf-8"))
HookGuardTestCase: Any = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))[
    "HookGuardTestCase"
]


class HookShellSyntaxTest(HookGuardTestCase):
    def assert_cases(self, name: str) -> None:
        for command, reason in BYPASSES[name]:
            with self.subTest(command=command):
                if sys.platform == "win32" and "/dev/" in reason:
                    self.skipTest("reason names a /dev path, which Windows does not have")
                command = command.replace("ln -s /repo", f"ln -s {self.repo.as_posix()}")
                if reason:
                    self.assert_denied([(command, reason)])
                else:
                    self.assertEqual(self.shell(command), (0, ""))

    def test_line_continuation_states_are_guarded(self):
        self.assert_cases("line continuation states")

    def test_command_path_expansions_follow_quoting_rules(self):
        self.assert_cases("command path expansions")

    def test_printf_select_and_loop_variables_respect_position(self):
        self.assert_cases("printf select and loop variables")

    def test_fd_redirections_and_spec_file_flags_are_guarded(self):
        self.assert_cases("fd redirections and spec file flags")

    def test_normalized_stdin_and_fd_paths_are_guarded(self):
        self.assert_cases("normalized stdin paths")

    def test_quoted_arithmetic_and_default_values_are_allowed(self):
        self.assert_cases("quoted arithmetic and default values")

    def test_nested_and_literal_heredocs_are_guarded(self):
        self.assert_cases("nested and literal heredocs")

    def test_shell_stdin_flag_and_source_separator_are_guarded(self):
        self.assert_cases("shell stdin flag and source separator")

    def test_stdin_replacement_redirections_are_guarded(self):
        self.assert_cases("stdin replacement redirections")

    def test_time_loops_and_non_literal_export_are_guarded(self):
        self.assert_cases("time loops and non-literal export")

    def test_special_parameter_substring_expansions_are_guarded(self):
        self.assert_cases("special parameter substring expansions")

    def test_heredoc_quote_escaping_is_preserved(self):
        self.assert_cases("heredoc quote escaping")

    def test_double_quoted_backticks_unescape_double_quotes(self):
        self.assert_cases("double-quoted backtick escaping")

    def test_escaped_braces_do_not_end_parameter_expansion(self):
        self.assert_cases("escaped braces in parameter expansion")

    def test_heredoc_delimiter_escapes_fail_closed(self):
        self.assert_cases("heredoc delimiter escapes")

    def test_leading_zero_fd_zero_redirections_invalidate_stdin(self):
        self.assert_cases("leading-zero fd-0 redirections")

    def test_getopts_override_variables_are_guarded(self):
        self.assert_cases("getopts override variables")

    def test_quoted_heredoc_operator_does_not_spoof_document(self):
        self.assert_cases("quoted heredoc operator spoof")

    def test_non_literal_shell_arguments_fail_closed(self):
        self.assert_cases("non-literal shell arguments")

    def test_fd_continuation_redirections_are_collapsed(self):
        self.assert_cases("fd continuation redirections")

    def test_ansi_c_nul_and_control_escapes_are_decoded(self):
        self.assert_cases("ansi-c nul and control escapes")

    def test_launched_wrapper_commands_are_expanded(self):
        self.assert_cases("launched wrapper commands")

    def test_git_remote_mirror_and_url_config_are_denied(self):
        self.assert_cases("git remote mirror and url config")

    def test_copier_trailing_flags_and_dd_writes_are_guarded(self):
        self.assert_cases("copier trailing flags and dd writes")

    def test_apostrophe_in_double_quoted_parameter_expansion(self):
        self.assert_cases("apostrophe in double-quoted parameter expansion")

    def test_long_bash_options_do_not_swallow_following_arguments(self):
        self.assert_cases("long bash options")

    def test_xargs_option_taking_wrappers_fail_closed(self):
        self.assert_cases("xargs option-taking wrappers")

    def test_git_remote_mutations_and_hooks_config_are_denied(self):
        self.assert_cases("git remote and hooks config")

    def test_directory_tracking_handles_oldpwd_stack_and_fallback(self):
        self.assert_cases("directory tracking transitions")

    def test_recursive_copy_hardlink_and_find_delete_are_guarded(self):
        self.assert_cases("recursive copy hardlink and find delete")

    def test_non_literal_orca_spec_values_are_denied(self):
        self.assert_cases("non-literal orca spec values")

    def test_dynamic_write_targets_fail_closed(self):
        self.assert_cases("dynamic write targets")

    def test_xargs_replace_and_nested_launchers_fail_closed(self):
        self.assert_cases("xargs replace and nested launchers")

    def test_conditional_and_pipeline_directory_tracking_are_conservative(self):
        self.assert_cases("conditional and pipeline directory tracking")

    def test_global_git_config_and_external_diff_are_denied(self):
        self.assert_cases("global git config and external diff")

    def test_symlink_node_eval_and_write_then_run_are_denied(self):
        self.assert_cases("symlink node eval and write then run")

    def test_literal_markdown_backticks_and_dollars_are_allowed(self):
        self.assert_cases("literal markdown backticks and dollars")

    def test_directory_tracking_propagates_across_chains_and_subshells(self):
        self.assert_cases("directory tracking and subshell propagation")

    def test_git_dash_c_updates_all_tracked_directories(self):
        self.assert_cases("git dash-C config file paths")

    def test_xargs_bsd_replace_string_fails_closed(self):
        self.assert_cases("xargs bsd replace string")

    def test_git_config_edit_and_editor_overrides_are_denied(self):
        self.assert_cases("git config edit and editor overrides")

    def test_interpreter_dynamic_code_piped_stdin_and_xargs_fail_closed(self):
        self.assert_cases("interpreter dynamic code piped stdin and xargs")

    def test_same_command_write_then_execute_is_denied(self):
        self.assert_cases("same-command write then execute")

    def test_interpreter_dynamic_flags_and_glob_targets_fail_closed(self):
        self.assert_cases("interpreter dynamic flags and glob targets")

    def test_non_definite_oldpwd_and_dirstack_transitions_preserve_dirs(self):
        self.assert_cases("non-definite oldpwd and dirstack transitions")

    def test_install_path_override_and_xargs_path_execution_are_denied(self):
        self.assert_cases("install path override and xargs path execution")

    def test_git_execution_flags_and_config_set_spoofing_are_denied(self):
        self.assert_cases("git execution flags and config set spoofing")

    def test_awk_protected_writes_and_shell_execution_are_denied(self):
        self.assert_cases("awk protected writes and shell execution")

    def test_interpreter_trailing_code_flags_do_not_skip_stdin_checks(self):
        self.assert_cases("interpreter trailing code flags")

    def test_interpreter_boolean_flags_and_loader_values_are_guarded(self):
        self.assert_cases("interpreter boolean flags and loader values")

    def test_awk_trailing_operands_environ_and_variable_pipes_are_guarded(self):
        self.assert_cases("awk trailing operands environ and variable pipes")

    def test_oldpwd_and_home_overrides_fail_closed(self):
        self.assert_cases("oldpwd and home overrides")

    def test_git_difftool_extcmd_and_protocol_ext_are_denied(self):
        self.assert_cases("git difftool extcmd and protocol ext")

    def test_code_flags_after_value_taking_options_are_guarded(self):
        self.assert_cases("code flags after value-taking options")

    def test_home_override_in_earlier_step_makes_bare_cd_unknown(self):
        self.assert_cases("home override from an earlier step")

    def test_abbreviated_git_options_and_push_ext_urls_are_denied(self):
        self.assert_cases("abbreviated git options and push ext urls")

    def test_awk_regex_alternation_is_allowed_and_command_pipes_are_denied(self):
        self.assert_cases("awk regex alternation and command pipes")

    def test_awk_comment_and_unrecognised_regex_quotes_do_not_hide_pipes(self):
        self.assert_cases("awk comment and unrecognised regex quotes")
