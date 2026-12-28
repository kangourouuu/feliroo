import json
import os
import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

HARNESS_DIR = Path(__file__).resolve().parent
REPO_ROOT = HARNESS_DIR.parents[1]
FIXTURES = HARNESS_DIR / "fixtures" / "hooks"
CASES = json.loads((FIXTURES / "shell-cases.json").read_text(encoding="utf-8"))
BYPASSES = json.loads((FIXTURES / "bypass-cases.json").read_text(encoding="utf-8"))
PROTECTED_FILES = (
    ".claude/settings.json",
    ".agents/hooks.json",
    ".agent-runs/run-log.jsonl",
    "link/settings.json",
)
SUPPORT = runpy.run_path(str(HARNESS_DIR / "fixtures" / "windows-test-support.py"))
fixture = runpy.run_path(str(FIXTURES / "hook-guard-test-case.py"))
HookGuardTestCase: Any = fixture["HookGuardTestCase"]
PAYLOADS, VALID_REPORT = fixture["PAYLOADS"], fixture["VALID_REPORT"]


def load_settings():
    return json.loads((REPO_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))


class HookGuardTest(HookGuardTestCase):
    def test_allowed_shell_commands(self):
        quoted = [case[0] for case in BYPASSES["quoted parentheses"]]
        for command in [*CASES["allow"], *BYPASSES["still allowed"], *quoted]:
            with self.subTest(command=command):
                self.assertEqual(self.shell(command), (0, ""))

    def test_denied_shell_commands(self):
        self.assert_denied(CASES["deny"])

    def test_quoted_or_escaped_names_are_still_guarded(self):
        self.assert_denied(BYPASSES["quoted names"])

    def test_heredoc_markers_in_comments_or_strings_hide_nothing(self):
        self.assert_denied(BYPASSES["heredoc markers"])

    def test_the_program_that_runs_is_matched_behind_wrappers(self):
        self.assert_denied(BYPASSES["program that runs"])

    def test_git_config_overrides_are_denied(self):
        self.assert_denied(BYPASSES["git config"])

    def test_shell_indirection_is_read_or_denied(self):
        self.assert_denied(BYPASSES["shell indirection"])

    def test_arithmetic_expansion_cannot_hide_shell_commands(self):
        self.assert_denied(BYPASSES["arithmetic expansion"])

    def test_unmodeled_bash_constructs_are_denied(self):
        self.assert_denied(BYPASSES["unmodeled bash constructs"])

    def test_expanded_command_names_are_denied(self):
        self.assert_denied(BYPASSES["command name expansions"])

    def test_decoded_unmodeled_commands_are_denied(self):
        self.assert_denied(BYPASSES["decoded commands"])

    def test_array_expansions_are_denied(self):
        self.assert_denied(BYPASSES["array expansions"])

    def test_write_redirections_and_commit_files_are_guarded(self):
        denied = [case for case in BYPASSES["write redirections and commit files"] if case[1]]
        self.assert_denied(denied)

    def test_line_continuation_and_shell_syntax_are_denied(self):
        for name in (
            "line continuations",
            "array and indirect expansions",
            "wrapper command names",
            "override assignments",
            "stdin paths and spec files",
        ):
            self.assert_denied(BYPASSES[name])

    def test_option_values_do_not_skip_the_spec_check(self):
        self.assert_denied(BYPASSES["spec options"])

    def test_wrapped_writes_to_protected_paths_are_denied(self):
        self.assert_denied(BYPASSES["protected writes"])

    def test_amend_that_opens_an_editor_is_denied(self):
        self.assert_denied(BYPASSES["amend with an editor"])

    def test_direct_merges_and_ref_updates_are_denied(self):
        self.assert_denied(BYPASSES["direct merges and ref updates"])

    def test_unknown_tools_and_events_are_denied(self):
        path = {"file_path": str(self.repo / "README.md"), "command": "git push origin develop"}
        for fields in (
            {"tool_name": "CustomTool"},
            {"tool_name": "NotebookEdit"},
            {"tool_name": "WebFetch"},
            {"hook_event_name": "Notification"},
            {"hook_event_name": "PostToolUse"},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.send("Edit", path, **fields)[0], 2)

    def test_commit_runs_the_quick_gate_and_shows_its_failure(self):
        self.assertEqual(self.shell("git commit -m '[chore] Add sample'")[0], 0)
        self.assertIn("quality-gate.py --quick", self.calls)
        self.answers["quality-gate.py --quick"] = ValueError("secrets: FAIL (exit 1)")
        code, message = self.shell("git commit -m '[chore] Add sample'")
        self.assertEqual((code, "secrets: FAIL" in message), (2, True))

    def test_commit_and_push_need_a_typed_branch(self):
        for branch in ("develop", "main", "user/sample", "chore", "docs/sample", ""):
            self.answers["git branch --show-current"] = f"{branch}\n"
            for command in (
                "git commit -m '[chore] Add sample'",
                "git push",
                "git push origin HEAD",
            ):
                with self.subTest(branch=branch, command=command):
                    code, message = self.shell(command)
                    self.assertEqual((code, "<type>/" in message), (2, True))

    def test_file_edits_of_protected_paths_are_denied(self):
        SUPPORT["symlink_or_skip"](self.repo / "link", self.repo / ".claude")
        self.write(".claude/settings.json", "{}")
        file_tools = (
            ("Edit", "file_path"),
            ("Write", "file_path"),
            ("MultiEdit", "file_path"),
            ("NotebookEdit", "notebook_path"),
        )
        for tool, field in file_tools:
            for name in PROTECTED_FILES:
                with self.subTest(tool=tool, name=name):
                    payload = {field: str(self.repo / name)}
                    code, message = self.send("Edit", payload, tool_name=tool)
                    self.assertEqual((code, "do not edit" in message), (2, True))
            for name in ("README.md", ".claude/skills/a/SKILL.md", ".agent-runs/report.md"):
                with self.subTest(tool=tool, name=name):
                    payload = {field: str(self.repo / name)}
                    self.assertEqual(self.send("Edit", payload, tool_name=tool), (0, ""))

    def test_errors_inside_a_guard_deny(self):
        self.answers["check-merge-gates.py 12"] = subprocess.TimeoutExpired("gates", 100)
        self.assertEqual(self.shell("gh pr merge 12")[0], 2)
        self.assertEqual(self.send("Bash", tool_input={"command": None})[0], 2)
        self.assertEqual(self.run_hook("not json")[0], 2)
        self.assertEqual(self.run_hook("{}")[0], 2)

    def test_interactive_session_can_stop(self):
        self.assertEqual(self.send("Stop"), (0, ""))

    def test_worker_stops_only_with_a_valid_report(self):
        self.write(".agent-runs/dispatch.json", '{"dispatch": "ctx_1", "pr": null}')
        code, message = self.send("Stop")
        self.assertEqual((code, "report.md" in message), (2, True))
        self.write(".agent-runs/report.md", "## Handoff\n\n**Status:** DONE\n")
        code, message = self.send("Stop")
        self.assertEqual((code, "missing subsection: ### Evidence" in message), (2, True))
        self.assertEqual(self.send("Stop", stop_hook_active=True), (0, ""))
        self.write(".agent-runs/report.md", "## Handoff\n\n**Status:** WAITING\n")
        self.assertEqual(self.send("Stop"), (0, ""))
        self.write(".agent-runs/report.md", VALID_REPORT)
        self.assertEqual(self.send("Stop"), (0, ""))

    def test_error_while_reading_the_report_keeps_the_worker_going(self):
        self.write(".agent-runs/dispatch.json", "{}")
        (self.repo / ".agent-runs" / "report.md").write_bytes(b"\xff\xfe\xff")
        self.assertEqual(self.send("Stop")[0], 2)

    def test_settings_block_on_failure_and_protect_the_same_paths(self):
        settings = load_settings()
        entries = settings["hooks"]["PreToolUse"]
        handlers = [hook for entry in entries for hook in entry["hooks"]]
        self.assertTrue(handlers)
        self.assertEqual({hook.get("onFailure") for hook in handlers}, {"block"})
        matchers = {tool for entry in entries for tool in entry["matcher"].split("|")}
        self.assertEqual(matchers, {"Bash", "Edit", "Write", "MultiEdit", "NotebookEdit"})
        protected = runpy.run_path(str(HARNESS_DIR / "protected-paths.py"))["HOOK_DENY"]
        expected = {f"Edit(/{path}{'**' * path.endswith('/')})" for path in protected}
        self.assertLessEqual(expected, set(settings["permissions"]["deny"]))

    def test_configured_commands_run_the_guard(self):
        for event, kind, expected in (("PreToolUse", "Bash", 2), ("Stop", "Stop", 0)):
            payload = PAYLOADS[kind] | {"cwd": str(self.repo), "stop_hook_active": True}
            payload["tool_input"] = {"command": "git push origin HEAD:develop"}
            for entry in load_settings()["hooks"][event]:
                done = subprocess.run(  # nosec B603
                    [SUPPORT["find_sh"](), "-c", entry["hooks"][0]["command"]],
                    env=os.environ | {"CLAUDE_PROJECT_DIR": str(REPO_ROOT)},
                    input=json.dumps(payload),
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(done.returncode, expected, done.stderr)
