import runpy
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quality-gate"
fixture = runpy.run_path(str(FIXTURES / "quality-gate-test-case.py"))
QualityGateTestCase: Any = fixture["QualityGateTestCase"]
CLEAN, SAMPLE = fixture["CLEAN"], fixture["SAMPLE"]
CHECK = "unchecked-code"
MESSAGE = "no check covers this code; extend the gate first"
UNCHECKED = (
    "backend/main.py",
    "web/app/page.tsx",
    "db/schema.sql",
    "web/APP.TSX",
    "scripts/loader.PY",
    "scripts/.hidden/bad.py",
    "scripts/site-packages/bad.py",
    "scripts/node_modules/bad.py",
    "scripts/__pycache__/bad.py",
    "scripts/CVS/bad.py",
    "scripts/tool.pyw",
    "backend/run.bash",
)
NOT_CODE = (
    "notes.md",
    "data/sources.yaml",
    "data/page.json",
    "data/page.html",
    "evals/diff.patch",
    ".githooks/commit-msg",
    ".githooks/pre-commit",
    ".githooks/pre-push",
)


class UncheckedCodeInTheGateTest(QualityGateTestCase):
    def assert_unchecked(self, names, *args):
        lines = self.assert_gate(1, {CHECK: "FAIL"}, *args).splitlines()
        reported = [line for line in lines if line.endswith(MESSAGE)]
        self.assertCountEqual(reported, [f"{name}: {MESSAGE}" for name in names])

    def test_each_unchecked_file_fails_the_gate_and_is_named(self):
        for name in UNCHECKED:
            with self.subTest(name=name):
                self.commit({name: CLEAN})
                self.assert_unchecked([name])
                (self.repo / name).unlink()

    def test_all_unchecked_files_are_named_in_one_run(self):
        self.commit(dict.fromkeys(UNCHECKED, CLEAN))
        self.assert_unchecked(UNCHECKED)

    def test_full_mode_fails_on_an_unchecked_file_already_on_the_base_branch(self):
        self.commit({"web/app/page.tsx": CLEAN})
        self.git("update-ref", "refs/remotes/origin/develop", "HEAD")
        self.commit({SAMPLE: "count: int = 2\n"})
        self.assert_unchecked(["web/app/page.tsx"])

    def test_full_mode_reads_the_head_commit_not_staged_files(self):
        self.write({"web/app/page.tsx": CLEAN})
        self.git("add", "web/app/page.tsx")
        self.assert_gate(0, {CHECK: "pass"})

    def test_quick_mode_fails_on_a_staged_file_and_ignores_an_unstaged_one(self):
        self.write({SAMPLE: "count: int = 2\n", "db/schema.sql": CLEAN, "web/page.ts": CLEAN})
        self.git("add", SAMPLE)
        self.assert_gate(0, {CHECK: "pass"}, "--quick")
        self.git("add", "db/schema.sql")
        self.assert_unchecked(["db/schema.sql"], "--quick")

    def test_quick_mode_with_nothing_staged_is_not_applicable(self):
        self.commit({"web/app/page.tsx": CLEAN})
        self.assert_gate(0, {CHECK: "not applicable"}, "--quick")

    def test_files_that_are_not_code_pass_in_both_modes(self):
        self.write(dict.fromkeys(NOT_CODE, "plain text\n"))
        self.git("add", "--all")
        self.assert_gate(0, {CHECK: "pass"}, "--quick")
        self.commit({})
        self.assert_gate(0, {CHECK: "pass"})
