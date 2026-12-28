import contextlib
import io
import json
import runpy
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
ANTIGRAVITY = HARNESS_DIR / "fixtures" / "antigravity"
fixture = runpy.run_path(str(HARNESS_DIR / "fixtures" / "hooks" / "hook-guard-test-case.py"))
HookGuardTestCase: Any = fixture["HookGuardTestCase"]


class HookGuardAntigravityLoopTest(HookGuardTestCase):
    def run_agent(self, text: str) -> tuple[int, Any, str]:
        out, errors = io.StringIO(), io.StringIO()
        with (
            mock.patch("sys.stdin", io.StringIO(text)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(errors),
        ):
            code = self.guard["main"](["--agent", "antigravity"], root=self.repo, run=self.run_fake)
        return code, json.loads(out.getvalue()), errors.getvalue()

    def test_unreadable_stop_answers_by_loop_flag(self):
        cases = {"stop-truncated-flag-set": "stop", "stop-truncated-flag-clear": "continue"}
        for name, answer in cases.items():
            with self.subTest(name):
                text = (ANTIGRAVITY / f"{name}.json").read_text(encoding="utf-8")
                code, decision, errors = self.run_agent(text)
                self.assertEqual((code, decision["decision"], errors), (0, answer, ""))
