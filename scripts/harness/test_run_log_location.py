import contextlib
import io
import json
import runpy
import shutil
import subprocess  # nosec B404
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "merge-gates"
TEMPLATE = Path(".github") / "pull_request_template.md"
SUPPORT = runpy.run_path(str(HARNESS_DIR / "record-run-test-support.py"))
git, read_entries, write_report = map(SUPPORT.get, ("git", "read_entries", "write_report"))
REAL_RUN = subprocess.run
LOG = Path(".agent-runs") / "run-log.jsonl"
PR = json.loads((FIXTURES / "pr-view.json").read_text(encoding="utf-8"))
REPLIES = {
    "view": json.dumps(PR),
    "checks": (FIXTURES / "pr-checks.json").read_text(encoding="utf-8"),
    "repos/kangourouuu/feliroo/pulls/10/reviews": "[]",
    "repos/{owner}/{repo}/pulls/10/files?per_page=100": "",
}


def fake_gh(command, **options):
    if command[:2] == ["git", "merge-tree"]:
        return subprocess.CompletedProcess(command, 0, "treehash\n", "")
    if command[0] != "gh":
        return REAL_RUN(command, **options)
    return subprocess.CompletedProcess(command, 0, REPLIES[command[2]], "")


def without_run_log(argv: list[str]) -> list[str]:
    position = argv.index("--run-log")
    return argv[:position] + argv[position + 2 :]


def copy_harness(root: Path) -> None:
    skipped = shutil.ignore_patterns("test_*", "fixtures", "__pycache__")
    shutil.copytree(HARNESS_DIR, root / "scripts" / "harness", ignore=skipped)
    (root / TEMPLATE).parent.mkdir()
    shutil.copy(HARNESS_DIR.parents[1] / TEMPLATE, root / TEMPLATE)


class RunLogLocationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.repo, self.worktree, self.plain = root / "main", root / "linked", root / "plain"
        self.repo.mkdir()
        self.plain.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
        git(self.repo, *identity, "commit", "-q", "--allow-empty", "-m", "init")
        git(self.repo, "worktree", "add", "-q", "-b", "chore/linked", str(self.worktree))
        for folder in (self.repo, self.worktree, self.plain):
            copy_harness(folder)

    def run_script(self, root: Path, name: str, argv: list[str]) -> tuple[int, str]:
        output = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=fake_gh),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            main = runpy.run_path(str(root / "scripts" / "harness" / name))["main"]
            return main(argv), output.getvalue()

    def write_log(self, root: Path) -> None:
        (root / LOG).parent.mkdir(exist_ok=True)
        entry = {"event": "finish", "pr": PR["number"], "dispatch": "ctx_1", "report": "ok"}
        (root / LOG).write_text(json.dumps(entry) + "\n", encoding="utf-8")

    def dispatch(self, root: Path) -> tuple[int, str]:
        argv = without_run_log(SUPPORT["dispatch_args"](Path("unused"), root))
        return self.run_script(root, "record-run.py", argv)

    def test_gates_read_the_main_repository_log(self):
        self.write_log(self.repo)
        for root in (self.repo, self.worktree):
            with self.subTest(root=root.name):
                code, output = self.run_script(root, "check-merge-gates.py", ["10"])
                self.assertIn("PASS 8. worker reports: 1 dispatches ok", output)
                self.assertEqual(code, 0, output)

    def test_gates_ignore_a_log_inside_the_worktree(self):
        self.write_log(self.worktree)
        code, output = self.run_script(self.worktree, "check-merge-gates.py", ["10"])
        self.assertEqual(code, 1, output)
        self.assertIn("FAIL 8. worker reports", output)

    def test_gates_fail_when_the_log_cannot_be_located(self):
        self.write_log(self.plain)
        code, output = self.run_script(self.plain, "check-merge-gates.py", ["10"])
        self.assertEqual(code, 1, output)
        self.assertIn("cannot locate the run log", output)

    def test_recorder_writes_to_the_main_repository_log_from_a_worktree(self):
        code, output = self.dispatch(self.worktree)
        self.assertEqual(code, 0, output)
        write_report(self.worktree)
        finish = without_run_log(SUPPORT["finish_args"](Path("unused"), pr="12"))
        code, output = self.run_script(self.worktree, "record-run.py", finish)
        self.assertEqual(code, 0, output)
        events = [(entry["event"], entry["pr"]) for entry in read_entries(self.repo / LOG)]
        self.assertEqual(events, [("dispatch", 12), ("finish", 12)])
        self.assertFalse((self.worktree / LOG).exists())

    def test_recorder_uses_an_explicit_log_instead_of_the_default(self):
        chosen = self.plain / "chosen.jsonl"
        argv = SUPPORT["dispatch_args"](chosen, self.worktree)
        code, output = self.run_script(self.worktree, "record-run.py", argv)
        self.assertEqual(code, 0, output)
        self.assertEqual(len(read_entries(chosen)), 1)
        self.assertFalse((self.repo / LOG).exists())

    def test_recorder_records_nothing_when_the_log_cannot_be_located(self):
        code, output = self.dispatch(self.plain)
        self.assertEqual(code, 2)
        self.assertIn("cannot locate the run log", output)
        self.assertFalse((self.plain / ".agent-runs").exists())

    def test_script_that_locates_the_log_is_guarded(self):
        guarded = runpy.run_path(str(HARNESS_DIR / "protected-paths.py"))["GUARDED_HARNESS"]
        self.assertIn("run-log-path.py", guarded)


if __name__ == "__main__":
    unittest.main()
