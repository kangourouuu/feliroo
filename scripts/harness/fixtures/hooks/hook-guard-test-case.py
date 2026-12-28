import contextlib
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

FIXTURES = Path(__file__).resolve().parent
HARNESS_DIR = FIXTURES.parents[1]
PAYLOADS = json.loads((FIXTURES / "claude-payloads.json").read_text(encoding="utf-8"))
SECTIONS = ("Target", "Change", "Allowed files", "Constraints", "Evidence")
VALID_SPEC = "**Status:** READY\n\n" + "".join(f"## {name}\n\nText\n\n" for name in SECTIONS)
VALID_SPEC += "## Business rule\n\nno"
REPORT_PARTS = ("Changed files", "Open items", "Evidence")
VALID_REPORT = "## Handoff\n\n**Dispatch:** ctx_1\n\n**Status:** DONE\n\n"
VALID_REPORT += "".join(f"### {name}\n\n- none\n\n" for name in REPORT_PARTS)
CLEANUP_PLAN = "  git push origin --delete chore/sample\n  git branch -D chore/sample\n"


class HookGuardTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve()
        self.write("valid.md", VALID_SPEC)
        self.write("invalid.md", "Do the work\n")
        branches = {"chore/sample": 12, "chore/kept": 12, "chore/unsaved": 13, "chore/open": None}
        log = [{"pr": pr, "branch": name, "dispatch": name} for name, pr in branches.items()]
        self.write(".agent-runs/run-log.jsonl", "\n".join(map(json.dumps, log)))
        self.guard = runpy.run_path(str(HARNESS_DIR / "hook-guard.py"))
        self.real_run = runpy.run_path(str(HARNESS_DIR / "hook-shell-guards.py"))["run_command"]
        self.calls: list[str] = []
        self.answers: dict[str, str | Exception] = {
            "git branch --show-current": "chore/sample\n",
            "git log -1 --format=%s": "[chore] Earlier subject\n",
            "git rev-parse --path-format=absolute --git-common-dir": f"{self.repo}/.git\n",
            "check-merge-gates.py 12": "PASS",
            "check-merge-gates.py 13": ValueError("FAIL 7. user approval: none"),
            "cleanup-pr-branches.py 12": CLEANUP_PLAN,
            "cleanup-pr-branches.py 13": ValueError("STOP: commits outside the reviewed head"),
            "quality-gate.py --quick": "lint: pass",
        }

    def write(self, name, text):
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_text(text, encoding="utf-8")

    def run_fake(self, command, cwd):
        if command[0] == sys.executable:
            command = [Path(command[1]).name, *command[2:]]
            if command[0] == "spec-check.py":
                return self.real_run(
                    [sys.executable, str(HARNESS_DIR / command[0]), *command[1:]], cwd
                )
        if command[:2] == ["git", "--list-cmds=main,others"]:
            return self.real_run(command, cwd)
        self.calls.append(" ".join(command))
        answer = self.answers[self.calls[-1]]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def run_hook(self, text):
        errors = io.StringIO()
        project = {"CLAUDE_PROJECT_DIR": str(self.repo)}
        with (
            mock.patch("sys.stdin", io.StringIO(text)),
            mock.patch.dict(os.environ, project),
            contextlib.redirect_stderr(errors),
        ):
            code = self.guard["main"](["--agent", "claude"], root=self.repo, run=self.run_fake)
        return code, errors.getvalue()

    def send(self, kind, tool_input=None, **fields):
        payload = PAYLOADS[kind] | {"cwd": str(self.repo)} | fields
        if tool_input:
            payload["tool_input"] = payload["tool_input"] | tool_input
        return self.run_hook(json.dumps(payload))

    def shell(self, command):
        command = command.replace("{VALID_SPEC}", VALID_SPEC).replace("/repo", str(self.repo))
        return self.send("Bash", {"command": command})

    def assert_denied(self, cases):
        for command, reason in cases:
            with self.subTest(command=command):
                code, message = self.shell(command)
                self.assertEqual(code, 2)
                self.assertIn(reason, message)
