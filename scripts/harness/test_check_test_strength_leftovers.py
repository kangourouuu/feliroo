import contextlib
import io
import os
import runpy
import subprocess  # nosec B404
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS / "check-test-strength-test-support.py"))
TemporaryFolderTestCase: Any = SUPPORT["TemporaryFolderTestCase"]
loading_test, make_repo = SUPPORT["loading_test"], SUPPORT["make_repo"]
read_sections, run_check = SUPPORT["read_sections"], SUPPORT["run_check"]
ADD_ENTRY = "def add(log):\n    log.append(1)\n"
START = f"""import subprocess
import sys


def start(beat):
    command = [sys.executable, "-c", {SUPPORT["BEAT"]!r}, beat]
    return subprocess.Popen(command)


def stop(child):
    child.kill()
"""


class LeftoversTest(TemporaryFolderTestCase):
    def make_entry_repo(self, *body):
        head = {"add-entry.py": ADD_ENTRY, "test_a.py": loading_test("add-entry.py", *body)}
        return make_repo(self.folder, {}, head)

    def test_left_child_in_test_group_is_stopped(self):
        beat = str(self.beat)
        test = loading_test(
            "start-child.py",
            "import time",
            f"child = SCRIPT['start']({beat!r})",
            "for _ in range(600):",
            f"    if not Path({beat!r}).exists():",
            "        time.sleep(0.05)",
            "time.sleep(0.5)",
            "SCRIPT['stop'](child)",
        )
        repo = make_repo(self.folder, {}, {"start-child.py": START, "test_a.py": test})
        sections = read_sections(run_check(repo))
        self.assert_only_in(sections, "unnoticed", "start-child.py:11: ")
        self.assertFalse(self.beat_grows())
        self.assertEqual(list(self.temporary.iterdir()), [])

    def test_unrelated_session_process_survives_the_run(self):
        repo = self.make_entry_repo("pass")
        unrelated, popen = [], subprocess.Popen
        command = [sys.executable, "-c", "import time; time.sleep(120)"]

        def start_beside(*args, **options):
            if "unittest" in args[0]:
                unrelated.append(popen(command, env=options["env"], start_new_session=True))
            return popen(*args, **options)

        try:
            with mock.patch.object(subprocess, "Popen", side_effect=start_beside):
                run_check(repo)
            time.sleep(0.5)
            self.assertTrue(unrelated)
            self.assertEqual({process.poll() for process in unrelated}, {None})
        finally:
            for process in unrelated:
                process.kill()
                process.wait()

    def assert_slow_test_has_ended(self):
        repo = self.make_entry_repo("import time", "time.sleep(60)")
        started, popen = [], subprocess.Popen

        def remember(*args, **options):
            started.append(popen(*args, **options))
            return started[-1]

        with mock.patch.object(subprocess, "Popen", side_effect=remember):
            run_check(repo, "--minutes", "0.08")
        tests = [process for process in started if "unittest" in process.args]
        self.assertTrue(tests)
        self.assertNotIn(None, [process.returncode for process in tests])

    def test_a_stopped_test_process_has_ended_before_the_run_goes_on(self):
        self.assert_slow_test_has_ended()

    @unittest.skipUnless(sys.platform == "win32", "only Windows has job objects")
    def test_a_test_process_outside_the_job_has_ended_too(self):
        kernel = SUPPORT["SCRIPT"]["trials"]["runs"]["KERNEL"]
        with mock.patch.object(kernel, "AssignProcessToJobObject", return_value=0):
            self.assert_slow_test_has_ended()

    def test_the_report_is_shown_before_a_folder_that_cannot_be_removed(self):
        repo = self.make_entry_repo("pass")
        summary = self.folder / "summary.md"
        cleanup = tempfile.TemporaryDirectory.cleanup

        def refuse(folder):
            if Path(folder.name).name.startswith("test-strength-"):
                raise PermissionError(folder.name)
            cleanup(folder)

        with (
            mock.patch.object(tempfile.TemporaryDirectory, "cleanup", refuse),
            mock.patch.object(time, "sleep"),
        ):
            output = run_check(repo, summary=summary)
        (left,) = self.temporary.iterdir()
        report, _, warning = output.partition("cannot remove ")
        self.assertIn("unnoticed: 1\n", report)
        self.assertIn(left.name, warning)
        self.assertEqual(summary.read_text(encoding="utf-8"), f"```text\n{report}```\n")

    def test_the_folder_is_removed_after_a_crash(self):
        repo = self.make_entry_repo("pass")
        main = SUPPORT["SCRIPT"]["main"]
        with (
            mock.patch.dict(main.__globals__, {"find_all_changes": mock.Mock(side_effect=OSError)}),
            contextlib.chdir(repo),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaises(OSError),
        ):
            main([])
        self.assertEqual(os.listdir(self.temporary), [])


if __name__ == "__main__":
    unittest.main()
