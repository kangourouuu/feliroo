import contextlib
import io
import json
import os
import runpy
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures"
ANTIGRAVITY = FIXTURES / "antigravity"
fixture = runpy.run_path(str(FIXTURES / "hooks" / "hook-guard-test-case.py"))
HookGuardTestCase: Any = fixture["HookGuardTestCase"]
PAYLOADS, VALID_REPORT = fixture["PAYLOADS"], fixture["VALID_REPORT"]
WAITING_REPORT = "## Handoff\n\n**Status:** WAITING\n"
DISPATCH = '{"dispatch": "ctx_1", "pr": null}'


def load_payload(name: str) -> str:
    return (ANTIGRAVITY / f"{name}.json").read_text(encoding="utf-8")


class HookGuardAntigravityTest(HookGuardTestCase):
    def run_agent(self, text: str, agent: str = "antigravity") -> tuple[int, str, str]:
        out, errors = io.StringIO(), io.StringIO()
        with (
            mock.patch("sys.stdin", io.StringIO(text)),
            mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.repo)}),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(errors),
        ):
            code = self.guard["main"](["--agent", agent], root=self.repo, run=self.run_fake)
        return code, out.getvalue(), errors.getvalue()

    def antigravity(self, name: str) -> tuple[int, Any, str]:
        code, out, err = self.run_agent(load_payload(name).replace("/repo", self.repo.as_posix()))
        return code, json.loads(out) if out else None, err

    def test_antigravity_shell_allow_is_json_on_stdout_with_exit_zero(self):
        self.assertEqual(
            self.antigravity("pre-tool-run-command-allow"), (0, {"decision": "allow"}, "")
        )

    def test_antigravity_shell_deny_is_json_on_stdout_with_exit_zero(self):
        code, decision, errors = self.antigravity("pre-tool-run-command-deny-settings")
        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("do not edit .claude/settings.json", decision["reason"])

    def test_antigravity_commit_with_pathspec_is_denied_in_json(self):
        code, decision, errors = self.antigravity("pre-tool-run-command-deny-commit-subject")
        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(decision["decision"], "deny")
        self.assertIn("stage files with git add in an earlier command", decision["reason"])

    def test_antigravity_edit_outside_protected_set_is_allowed(self):
        self.assertEqual(
            self.antigravity("pre-tool-edit-file-allow"), (0, {"decision": "allow"}, "")
        )

    def test_antigravity_edit_of_claude_settings_is_denied(self):
        code, decision, _ = self.antigravity("pre-tool-edit-file-deny-settings")
        self.assertEqual((code, decision["decision"]), (0, "deny"))
        self.assertIn("do not edit", decision["reason"])

    def test_antigravity_write_to_agents_hooks_is_denied(self):
        code, decision, _ = self.antigravity("pre-tool-write-file-deny-agents-hooks")
        self.assertEqual((code, decision["decision"]), (0, "deny"))
        self.assertIn(".agents/hooks.json", decision["reason"])

    def test_antigravity_unknown_tool_is_denied(self):
        code, decision, _ = self.antigravity("pre-tool-unknown-tool-deny")
        self.assertEqual((code, decision["decision"]), (0, "deny"))
        self.assertIn("no guard is defined for tool view_file", decision["reason"])

    def test_antigravity_guard_error_at_pre_tool_use_denies(self):
        self.answers["check-merge-gates.py 12"] = RuntimeError("gate crashed")
        code, decision, _ = self.antigravity("pre-tool-run-command-gate-error")
        self.assertEqual((code, decision["decision"]), (0, "deny"))
        self.assertIn("gate crashed", decision["reason"])

    def test_antigravity_payload_without_command_denies(self):
        code, decision, _ = self.antigravity("pre-tool-run-command-missing-command")
        self.assertEqual((code, decision["decision"]), (0, "deny"))
        self.assertIn("CommandLine", decision["reason"])

    def test_antigravity_stop_continues_on_missing_report(self):
        self.write(".agent-runs/dispatch.json", DISPATCH)
        code, decision, _ = self.antigravity("stop-first-attempt")
        self.assertEqual((code, decision["decision"]), (0, "continue"))
        self.assertIn("report.md", decision["reason"])

    def test_antigravity_stop_continues_on_invalid_report(self):
        self.write(".agent-runs/dispatch.json", DISPATCH)
        self.write(".agent-runs/report.md", "## Handoff\n\n**Status:** DONE\n")
        code, decision, _ = self.antigravity("stop-first-attempt")
        self.assertEqual((code, decision["decision"]), (0, "continue"))
        self.assertIn("missing subsection: ### Evidence", decision["reason"])

    def test_antigravity_stop_continues_on_unreadable_report(self):
        self.write(".agent-runs/dispatch.json", DISPATCH)
        (self.repo / ".agent-runs" / "report.md").write_bytes(b"\xff\xfe\xff")
        code, decision, _ = self.antigravity("stop-first-attempt")
        self.assertEqual((code, decision["decision"]), (0, "continue"))

    def test_antigravity_stop_allows_a_valid_done_report(self):
        self.write(".agent-runs/dispatch.json", DISPATCH)
        self.write(".agent-runs/report.md", VALID_REPORT)
        self.assertEqual(self.antigravity("stop-first-attempt"), (0, {"decision": "stop"}, ""))

    def test_antigravity_stop_allows_waiting_report(self):
        self.write(".agent-runs/dispatch.json", DISPATCH)
        self.write(".agent-runs/report.md", WAITING_REPORT)
        self.assertEqual(self.antigravity("stop-first-attempt"), (0, {"decision": "stop"}, ""))

    def test_antigravity_stop_allows_when_continuation_active(self):
        self.write(".agent-runs/dispatch.json", DISPATCH)
        self.assertEqual(
            self.antigravity("stop-continuation-active"), (0, {"decision": "stop"}, "")
        )

    def test_antigravity_stop_allows_interactive_session_without_dispatch(self):
        self.assertEqual(self.antigravity("stop-first-attempt"), (0, {"decision": "stop"}, ""))

    def test_antigravity_root_falls_back_to_git_above_cwd(self):
        (self.repo / ".git").mkdir()
        payload = json.loads(load_payload("pre-tool-run-command-allow"))
        payload.pop("workspacePaths")
        payload["cwd"] = str(self.repo)
        code, out, errors = self.run_agent(json.dumps(payload))
        self.assertEqual((code, json.loads(out), errors), (0, {"decision": "allow"}, ""))

    def test_antigravity_without_any_git_root_denies(self):
        payload = json.loads(load_payload("pre-tool-run-command-allow"))
        payload.pop("workspacePaths")
        payload["cwd"] = str(self.repo)
        code, out, _ = self.run_agent(json.dumps(payload))
        self.assertEqual((code, json.loads(out)["decision"]), (0, "deny"))
        self.assertIn("no .git directory at or above", json.loads(out)["reason"])

    def test_antigravity_relative_cwd_without_workspace_denies(self):
        payload = json.loads(load_payload("pre-tool-run-command-allow"))
        payload.pop("workspacePaths")
        payload["cwd"] = "relative/dir"
        code, out, _ = self.run_agent(json.dumps(payload))
        self.assertEqual((code, json.loads(out)["decision"]), (0, "deny"))
        self.assertIn("is not an absolute path", json.loads(out)["reason"])

    def test_antigravity_unknown_event_denies(self):
        payload = json.loads(load_payload("pre-tool-run-command-allow"))
        payload["hookEventName"] = "PostToolUse"
        code, out, _ = self.run_agent(json.dumps(payload))
        self.assertEqual((code, json.loads(out)["decision"]), (0, "deny"))
        self.assertIn("no guard is defined for event PostToolUse", json.loads(out)["reason"])

    def test_antigravity_non_object_payload_denies(self):
        code, out, _ = self.run_agent("[]")
        self.assertEqual((code, json.loads(out)["decision"]), (0, "deny"))
        self.assertIn("must be a JSON object", json.loads(out)["reason"])

    def test_claude_deny_still_exits_two_with_stderr_and_no_stdout(self):
        payload = PAYLOADS["Bash"] | {"cwd": str(self.repo)}
        payload["tool_input"] = {"command": "echo x > .claude/settings.json"}
        code, out, errors = self.run_agent(json.dumps(payload), agent="claude")
        self.assertEqual((code, out, "do not edit .claude/settings.json" in errors), (2, "", True))

    def test_claude_stop_still_exits_two_on_missing_report(self):
        self.write(".agent-runs/dispatch.json", DISPATCH)
        payload = PAYLOADS["Stop"] | {"cwd": str(self.repo)}
        code, out, errors = self.run_agent(json.dumps(payload), agent="claude")
        self.assertEqual((code, out, "report.md" in errors), (2, "", True))

    def test_antigravity_stop_with_invalid_json_continues(self):
        code, decision, errors = self.antigravity("stop-truncated-invalid")
        self.assertEqual((code, decision["decision"], errors), (0, "continue", ""))

    def test_antigravity_stop_without_root_follows_loop_flag(self):
        flagged = self.antigravity("stop-no-root-continuation-active")
        first = self.antigravity("stop-no-root-first-attempt")
        self.assertEqual(flagged, (0, {"decision": "stop"}, ""))
        self.assertEqual((first[0], first[1]["decision"], first[2]), (0, "continue", ""))

    def test_antigravity_adapter_load_failure_fails_closed(self):
        with mock.patch.object(runpy, "run_path", side_effect=RuntimeError("broken")):
            code, decision, errors = self.antigravity("pre-tool-run-command-allow")
            self.assertEqual((code, decision["decision"], errors), (0, "deny", ""))
            self.assertIn("broken", decision["reason"])
            code, decision, errors = self.antigravity("stop-first-attempt")
            self.assertEqual((code, decision["decision"], errors), (0, "continue", ""))
            code, decision, errors = self.antigravity("stop-continuation-active")
            self.assertEqual((code, decision["decision"], errors), (0, "stop", ""))

    def test_antigravity_run_command_with_cwd_is_denied(self):
        code, decision, errors = self.antigravity("pre-tool-run-command-deny-cwd")
        self.assertEqual((code, decision["decision"], errors), (0, "deny", ""))
        self.assertIn("run_command with a Cwd argument is not supported", decision["reason"])
        allowed = self.antigravity("pre-tool-run-command-allow")
        self.assertEqual(allowed, (0, {"decision": "allow"}, ""))
