import os
import runpy
import signal
import subprocess  # nosec B404
import sys
import time
import unittest
from pathlib import Path
from typing import Any

HARNESS = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS / "check-test-strength-test-support.py"))
TemporaryFolderTestCase: Any = SUPPORT["TemporaryFolderTestCase"]
loading_test, make_repo = SUPPORT["loading_test"], SUPPORT["make_repo"]
ADD_ENTRY = "def add(log):\n    log.append(1)\n"


class ForcedStopsTest(TemporaryFolderTestCase):
    def wait_until(self, condition):
        end = time.monotonic() + 30
        while not condition():
            self.assertLess(time.monotonic(), end, "the condition never became true")
            time.sleep(0.05)

    def start_endless_check(self, *launcher):
        beat = f"subprocess.run([sys.executable, '-c', {SUPPORT['BEAT']!r}, {str(self.beat)!r}])"
        test = loading_test("add-entry.py", "import subprocess, sys", beat)
        repo = make_repo(self.folder, {}, {"add-entry.py": ADD_ENTRY, "test_a.py": test})
        run = subprocess.Popen(  # nosec B603
            [*launcher, sys.executable, str(SUPPORT["SCRIPT_PATH"])],
            cwd=repo,
            env=os.environ | {"TMPDIR": str(self.temporary)},
            stdout=subprocess.DEVNULL,
        )
        self.wait_until(self.beat.exists)
        return run

    def assert_signal_removes_the_copy(self, run, number):
        run.send_signal(number)
        self.assertNotEqual(run.wait(30), 0)
        self.assertFalse(self.beat_grows())
        self.assertEqual(list(self.temporary.iterdir()), [])

    @unittest.skipIf(sys.platform == "win32", "Windows ends a process without a signal")
    def test_a_termination_signal_removes_the_copy(self):
        self.assert_signal_removes_the_copy(self.start_endless_check(), signal.SIGTERM)

    @unittest.skipIf(sys.platform == "win32", "Windows has no hangup signal")
    def test_a_closed_terminal_removes_the_copy(self):
        self.assert_signal_removes_the_copy(self.start_endless_check(), signal.SIGHUP)

    @unittest.skipIf(sys.platform == "win32", "Windows has no hangup signal")
    def test_a_run_that_ignores_a_closed_terminal_goes_on(self):
        run = self.start_endless_check("nohup")
        run.send_signal(signal.SIGHUP)
        self.assertTrue(self.beat_grows())
        self.assert_signal_removes_the_copy(run, signal.SIGTERM)

    @unittest.skipUnless(sys.platform == "win32", "only Windows has job objects")
    def test_a_forced_kill_ends_the_test_process(self):
        run = self.start_endless_check()
        run.kill()
        run.wait(30)
        self.wait_until(lambda: not self.beat_grows())


if __name__ == "__main__":
    unittest.main()
