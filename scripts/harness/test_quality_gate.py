import runpy
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quality-gate"
fixture = runpy.run_path(str(FIXTURES / "quality-gate-test-case.py"))
QualityGateTestCase: Any = fixture["QualityGateTestCase"]
ACCESS_KEY_LINE, CLEAN, RECORDED = (
    fixture[name] for name in ("ACCESS_KEY_LINE", "CLEAN", "RECORDED")
)
SAMPLE, SCAN = fixture["SAMPLE"], fixture["SCAN"]
FULL_CHECKS = ("lint", "format", "types", "build", "security", SCAN)
QUICK_CHECKS = ("lint", "format", SCAN)
BADLY_FORMATTED = RECORDED["format"]["source"]


class QualityGateTest(QualityGateTestCase):
    def update_baseline(self):
        self.write({".secrets.baseline": '{"results": {"notes.txt": 1}}\n'})

    def snapshot(self):
        files = {
            path.relative_to(self.repo): path.read_bytes()
            for path in self.repo.rglob("*")
            if path.is_file() and ".git" not in path.relative_to(self.repo).parts
        }
        return files, self.git("status", "--porcelain", "--ignored")

    def test_clean_change_passes_every_check(self):
        self.commit({SAMPLE: "count: int = 2\n"})
        self.assert_gate(0, dict.fromkeys(FULL_CHECKS, "pass"))

    def test_each_check_catches_its_seeded_failure(self):
        for broken in ("lint", "format", "types", "security"):
            with self.subTest(check=broken):
                self.commit({SAMPLE: RECORDED[broken]["source"]})
                expected = dict.fromkeys(FULL_CHECKS, "pass") | {broken: "FAIL (exit 1)"}
                self.assert_gate(1, expected)

        self.commit({SAMPLE: "def broken(:\n"})
        self.assert_gate(1, {"build": "FAIL (exit 1)"})

    def test_new_secret_fails_with_hook_exit_1(self):
        self.commit({"notes.txt": ACCESS_KEY_LINE})
        self.assertIn("notes.txt:1", self.assert_gate(1, {SCAN: "FAIL (exit 1)"}))

    def test_baseline_line_shift_fails_with_hook_exit_3_and_keeps_the_tree(self):
        self.commit({"notes.txt": ACCESS_KEY_LINE})
        self.update_baseline()
        self.commit({})
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")
        self.commit({"notes.txt": "\n\n" + ACCESS_KEY_LINE})
        before = self.snapshot()
        self.assertIn("reviewed update", self.assert_gate(1, {SCAN: "FAIL (exit 3)"}))
        self.assertEqual(self.snapshot(), before)

    def test_committed_non_empty_baseline_update_passes(self):
        self.commit({"notes.txt": ACCESS_KEY_LINE})
        self.update_baseline()
        self.commit({})
        self.assertIn("notes.txt", (self.repo / ".secrets.baseline").read_text())
        self.assert_gate(0, {SCAN: "pass"})

    def test_baseline_missing_from_the_head_commit_fails(self):
        (self.repo / ".secrets.baseline").unlink()
        self.commit({"notes.txt": "plain\n"})
        self.assert_gate(1, {SCAN: "FAIL (no .secrets.baseline in the head commit)"})

    def test_working_tree_is_unchanged_after_full_and_quick_runs(self):
        self.commit({SAMPLE: "count: int = 2\n"})
        self.write({"staged.py": BADLY_FORMATTED})
        self.git("add", "staged.py")
        self.write({SAMPLE: BADLY_FORMATTED, "untracked.py": "x=1\n", "ignored.txt": "x\n"})
        before = self.snapshot()
        for args in ((), ("--quick",)):
            self.run_gate(*args)
            self.assertEqual(self.snapshot(), before, args)

    def test_full_mode_judges_the_commit_not_uncommitted_edits(self):
        self.commit({SAMPLE: BADLY_FORMATTED})
        self.write({SAMPLE: CLEAN})
        self.assert_gate(1, {"format": "FAIL (exit 1)"})

    def test_quick_mode_judges_staged_content_with_three_checks(self):
        self.write({SAMPLE: BADLY_FORMATTED})
        self.assert_gate(0, dict.fromkeys(QUICK_CHECKS, "not applicable"), "--quick")
        self.git("add", SAMPLE)
        self.write({SAMPLE: CLEAN})
        output = self.assert_gate(1, {"format": "FAIL (exit 1)", "lint": "pass"}, "--quick")
        for check in set(FULL_CHECKS) - set(QUICK_CHECKS):
            self.assertNotIn(f"{check}:", output)

    def ruff_targets(self, *args):
        targets = {}

        def recording_runner(command, cwd, env):
            tool = command[command.index("--") + 1 :] if command[0] == "uv" else []
            if tool[:1] == ["ruff"]:
                targets[tool[1]] = tool[tool.index("--", 2) + 1 :]
            return self.fake_runner(command, cwd, env)

        self.run_gate(*args, runner=recording_runner)
        return targets

    def test_full_mode_lints_and_formats_every_tracked_python_file(self):
        self.commit({"untouched.py": BADLY_FORMATTED})
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")
        self.commit({SAMPLE: "count: int = 2\n"})
        targets = self.ruff_targets()
        self.assertCountEqual(targets["check"], [SAMPLE, "untouched.py"])
        self.assertCountEqual(targets["format"], [SAMPLE, "untouched.py"])

    def test_quick_mode_lints_and_formats_only_staged_python_files(self):
        self.commit({"untouched.py": BADLY_FORMATTED})
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")
        self.write({SAMPLE: "count: int = 2\n", "unstaged.py": CLEAN})
        self.git("add", SAMPLE)
        self.assertEqual(self.ruff_targets("--quick"), {"check": [SAMPLE], "format": [SAMPLE]})

    def test_deleted_or_unmatched_files_make_a_check_not_applicable(self):
        harness_checks = dict.fromkeys(("types", "build", "security"), "not applicable")
        python_checks = dict.fromkeys(("lint", "format"), "not applicable")
        (self.repo / SAMPLE).unlink()
        self.commit({})
        self.assert_gate(0, dict.fromkeys(FULL_CHECKS, "not applicable"))
        self.commit({"notes.md": "Plain text\n"})
        self.assert_gate(0, harness_checks | python_checks | {SCAN: "pass"})
        self.commit({"scripts/other.py": CLEAN})
        self.assert_gate(0, dict.fromkeys(FULL_CHECKS, "pass"))

    def test_file_names_with_spaces_accents_and_dashes_are_checked(self):
        for name in ("thẻ xanh.py", "-dash.py"):
            with self.subTest(name=name):
                self.commit({name: BADLY_FORMATTED})
                self.assertIn(name, self.assert_gate(1, {"format": "FAIL (exit 1)"}))
                self.commit({name: CLEAN})

    def test_changes_made_only_on_the_base_branch_are_ignored(self):
        self.git("switch", "-q", "-c", "work")
        self.commit({SAMPLE: "count: int = 2\n"})
        self.git("switch", "-q", "main")
        self.commit({"base-only.py": BADLY_FORMATTED})
        self.git("switch", "-q", "work")
        self.assert_gate(0, {"format": "pass"}, "--base", "main")

    def test_injected_runner_gets_every_tool_and_no_call_reaches_uv(self):
        self.commit({SAMPLE: "count: int = 2\n"})
        tools = []

        def recording_runner(command, cwd, env):
            tools.append(command[0])
            return self.fake_runner(command, cwd, env)

        self.assert_gate(0, dict.fromkeys(FULL_CHECKS, "pass"), runner=recording_runner)
        self.assertEqual(tools.count("uv"), 5)
        self.assertEqual(self.uv_calls, [])

    def test_default_runner_calls_the_pinned_tools_and_fails_without_uv(self):
        self.commit({SAMPLE: "count: int = 2\n"})
        expected = {"lint": "FAIL (missing tool: uv)", "build": "pass"}
        self.assert_gate(1, expected, runner=None)
        prefix = ["uv", "run", "--quiet", "--no-project", "--python", "3.14", "--with"]
        self.assertEqual([call[:7] for call in self.uv_calls], [prefix] * 5)
        tools = ["ruff==0.17.7", "ruff==0.17.7", "mypy==2.4.1", "bandit==1.9.4"]
        self.assertEqual([call[7] for call in self.uv_calls], [*tools, "detect-secrets==1.5.0"])

    def test_tool_that_cannot_be_fetched_fails(self):
        self.commit({SAMPLE: "count: int = 2\n"})

        def offline_runner(command, cwd, env):
            if command[0] == "uv":
                return subprocess.CompletedProcess(command, 2, "", "error: Failed to fetch")
            return self.gate.run_command(command, cwd, env)

        output = self.assert_gate(
            1, {"lint": "FAIL (exit 2)", "build": "pass"}, runner=offline_runner
        )
        self.assertIn("Failed to fetch", output)

    def test_unknown_base_fails(self):
        self.assertIn("no-such-ref", self.assert_gate(1, {}, "--base", "no-such-ref"))
