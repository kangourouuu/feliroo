import _thread
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS / "check-test-strength-test-support.py"))
StrengthTestCase: Any = SUPPORT["StrengthTestCase"]
TemporaryFolderTestCase: Any = SUPPORT["TemporaryFolderTestCase"]
loading_test, make_repo, git = SUPPORT["loading_test"], SUPPORT["make_repo"], SUPPORT["git"]
read_sections, run_check = SUPPORT["read_sections"], SUPPORT["run_check"]
TRY_CHANGES = SUPPORT["SCRIPT"]["trials"]["try_changes"]
SUPPORT["GIT_SETTINGS"] |= {
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "maintenance.auto",
    "GIT_CONFIG_VALUE_0": "false",
}

WAIT = f"""import subprocess
import sys
import time


def wait(ready, beat):
    while not ready:
        if time.monotonic() > END:
            raise TimeoutError
        subprocess.run([sys.executable, "-c", LOOP, beat])


LIMIT = 60
END = time.monotonic() + LIMIT
LOOP = {SUPPORT["BEAT"]!r}
"""
HOSTILE = '''def show(names, log):
    log.append("::error::one ##[error]two ``` </code> \u202e tiếng Việt")
    log.append(
        """
::set-output name=a::b
```
## heading
"""
    )
'''


def wait_until(condition):
    end = time.monotonic() + 30
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("the condition never became true")
        time.sleep(0.05)


class CheckoutTest(TemporaryFolderTestCase):
    def make_endless_repo(self, call):
        head = {
            "wait-for-page.py": WAIT,
            "test_wait_for_page.py": loading_test("wait-for-page.py", call),
        }
        return make_repo(self.folder, {}, head)

    def read_checkout(self, repo):
        files = {
            path.relative_to(repo): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in repo.rglob("*")
            if path.is_file()
        }
        return files, git(repo, "worktree", "list"), git(repo, "for-each-ref")

    def test_a_change_that_never_ends_is_noticed_and_leaves_no_process(self):
        repo = self.make_endless_repo(f"SCRIPT['wait'](True, {str(self.beat)!r})")
        with mock.patch.dict(TRY_CHANGES.__globals__, {"LEAST_SECONDS": 3}):
            sections = read_sections(run_check(repo))
        ended = [line for line in sections["noticed"] if "wait-for-page.py:7:" in line]
        self.assertEqual(len(ended), 1, sections)
        self.assertIn("time limit", ended[0])
        self.assertTrue(self.beat.exists())
        self.assertFalse(self.beat_grows())
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_endless_programs_exit_by_themselves_without_a_stop_signal(self):
        program = WAIT.replace("LIMIT = 60", "LIMIT = 1")
        for beat in (self.beat, self.folder / "removed" / "beat.txt"):
            with self.subTest(folder=beat.parent.name):
                command = [sys.executable, "-c", f"{program}\nwait(False, {str(beat)!r})"]
                run = subprocess.run(  # nosec B603
                    command, check=False, stderr=subprocess.PIPE, text=True, timeout=20
                )
                self.assertIn("TimeoutError", run.stderr)
        self.assertFalse(self.beat_grows())

    def test_a_run_does_not_change_the_checkout(self):
        head = {
            "add-entry.py": "def add(log):\n    log.append(1)\n",
            "test_add_entry.py": loading_test(
                "add-entry.py",
                '(HARNESS / "add-entry.py").write_text("")',
                '(HARNESS / "left-behind.txt").write_text("")',
            ),
        }
        repo = make_repo(self.folder, {}, head)
        (repo / "scripts" / "harness" / "unsaved.py").write_text("print(1)\n")
        before = self.read_checkout(repo)
        report = run_check(repo)
        self.assertEqual(self.read_checkout(repo), before)
        self.assertNotIn("unsaved.py", report)
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_a_copy_has_no_way_back_to_the_checkout(self):
        remotes = "subprocess.check_output(['git', 'remote'], cwd=HARNESS)"
        head = {
            "add-entry.py": "def add(log):\n    log.append(1)\n",
            "test_add_entry.py": loading_test(
                "add-entry.py", "import subprocess", f"self.assertEqual({remotes}, b'')"
            ),
        }
        sections = read_sections(run_check(make_repo(self.folder, {}, head)))
        self.assertEqual(len(sections["unnoticed"]), 1, sections)

    def test_a_stopped_run_ends_its_tests_and_removes_the_copy(self):
        repo = self.make_endless_repo(f"SCRIPT['wait'](False, {str(self.beat)!r})")
        before = self.read_checkout(repo)

        def stop():
            wait_until(self.beat.exists)
            _thread.interrupt_main()

        stopper = threading.Thread(target=stop)
        stopper.start()
        self.addCleanup(stopper.join)
        with self.assertRaises(KeyboardInterrupt):
            run_check(repo)
        self.assertFalse(self.beat_grows())
        self.assertEqual(self.read_checkout(repo), before)
        self.assertEqual(list(self.temporary.iterdir()), [])


class ReportAsDataTest(StrengthTestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name).resolve()
        head = {
            "show-page.py": HOSTILE,
            "test_show_page.py": loading_test("show-page.py", 'print("::error::from a test")'),
        }
        cls.summary = folder / "summary.md"
        cls.summary.write_text("earlier step\n", encoding="utf-8")
        cls.report = run_check(make_repo(folder, {}, head), summary=cls.summary)

    def test_changed_lines_cannot_start_a_workflow_command(self):
        self.assertIn("one", self.report)
        for line in self.report.splitlines():
            self.assertFalse(line.lstrip().startswith("::"), line)
        self.assertNotIn("##[", self.report)
        self.assertNotIn("from a test", self.report)

    def test_a_changed_line_stays_on_one_plain_line(self):
        self.assertEqual(len(read_sections(self.report)["unnoticed"]), 2)
        self.assertTrue(self.report.replace("\n", "").isascii())
        self.assertTrue(self.report.replace("\n", "").isprintable())

    def test_the_summary_holds_the_whole_report_in_one_closed_block(self):
        text = self.summary.read_text(encoding="utf-8")
        self.assertEqual(text, f"earlier step\n```text\n{self.report}```\n")
        fences = [line for line in text.splitlines() if line.lstrip().startswith("```")]
        self.assertEqual(fences, ["```text", "```"])


if __name__ == "__main__":
    unittest.main()
