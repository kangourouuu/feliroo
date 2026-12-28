import runpy
import unittest
from pathlib import Path
from typing import Any

HARNESS = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS / "check-test-strength-test-support.py"))
StrengthTestCase: Any = SUPPORT["StrengthTestCase"]
loading_test, make_repo = SUPPORT["loading_test"], SUPPORT["make_repo"]
read_sections, run_check = SUPPORT["read_sections"], SUPPORT["run_check"]
ADD_ENTRY = "def add(log):\n    log.append(1)\n"
FAILING = "tests left out because they fail without a change"
UNSTABLE = "tests left out because their result does not repeat"
TOO_SLOW = "tests that ran out of time without a change"
NOTICING_TEST = loading_test(
    "add-entry.py", "log = []", 'SCRIPT["add"](log)', "self.assertEqual(log, [1])"
)


class RepeatedRunsTest(StrengthTestCase):
    def setUp(self):
        self.folder = self.make_folder()

    def check_entry(self, head, *args, base=None, script=ADD_ENTRY):
        repo = make_repo(self.folder, base or {}, {"add-entry.py": script, **head})
        return read_sections(run_check(repo, *args))

    def counting_test(self, check):
        runs = str(self.folder / "runs.txt")
        return loading_test(
            "add-entry.py",
            f"with open({runs!r}, 'a+') as file:",
            "    file.write('x')",
            "    file.seek(0)",
            "    run = len(file.read())",
            check,
        )

    def test_a_file_left_by_another_test_does_not_make_a_change_noticed(self):
        left = '(HARNESS / "left.txt")'
        older = loading_test("add-entry.py", f"self.assertFalse({left}.exists())")
        newer = loading_test("add-entry.py", f'{left}.write_text("")')
        sections = self.check_entry({"test_z.py": newer}, base={"test_a.py": older})
        self.assert_only_in(sections, "unnoticed", "add-entry.py:2: ")

    def test_a_temporary_folder_left_by_an_earlier_run_is_gone(self):
        test = loading_test(
            "add-entry.py", "import tempfile", '(Path(tempfile.gettempdir()) / "fixed").mkdir()'
        )
        sections = self.check_entry({"test_a.py": test})
        self.assert_only_in(sections, "unnoticed", "add-entry.py:2: ")

    def test_a_test_that_needs_a_clean_checkout_does_not_notice_a_change(self):
        diff = "subprocess.check_call(['git', 'diff', '--exit-code'{}], cwd=HARNESS)"
        test = loading_test(
            "add-entry.py", "import subprocess", diff.format(""), diff.format(", 'HEAD'")
        )
        sections = self.check_entry({"test_a.py": test})
        self.assert_only_in(sections, "unnoticed", "add-entry.py:2: ")

    def test_a_test_that_does_not_repeat_its_result_is_left_out_by_name(self):
        for number, check in enumerate(("assertNotEqual(run, 2)", "assertLess(run, 2)")):
            with self.subTest(check=check):
                self.folder = self.make_folder()
                sections = self.check_entry({"test_a.py": self.counting_test(f"self.{check}")})
                self.assertEqual(sections[UNSTABLE], ["- scripts/harness/test_a.py"], number)
                self.assertEqual(sections[FAILING], [])
                self.assert_only_in(sections, "not valid", "add-entry.py:2: ")

    def test_a_stable_test_still_notices_after_an_unstable_one(self):
        unstable = self.counting_test("self.assertNotEqual(run, 2)")
        sections = self.check_entry({"test_a.py": unstable, "test_b.py": NOTICING_TEST})
        self.assert_only_in(sections, "noticed", "(scripts/harness/test_b.py)")
        self.assertEqual(sections[UNSTABLE], ["- scripts/harness/test_a.py"])

    def test_a_test_that_proves_unstable_later_loses_what_it_noticed_before(self):
        test = self.counting_test("self.assertIn(run, (1, 3))")
        script = f"{ADD_ENTRY}    log.append(2)\n"
        sections = self.check_entry({"test_a.py": test}, "--jobs", "1", script=script)
        self.assertEqual(sections["noticed"], [])
        self.assertEqual(len(sections["not valid"]), 2, sections)
        self.assertEqual(sections[UNSTABLE], ["- scripts/harness/test_a.py"])

    def test_a_confirmed_failure_is_noticed(self):
        sections = self.check_entry({"test_a.py": NOTICING_TEST})
        self.assert_only_in(sections, "noticed", "add-entry.py:2: ")
        self.assertEqual(sections[UNSTABLE], [])

    def test_a_slow_test_is_not_listed_as_failing(self):
        slow = loading_test("add-entry.py", "import time", "time.sleep(60)")
        fast = loading_test("add-entry.py", "pass")
        sections = self.check_entry({"test_a.py": slow, "test_b.py": fast}, "--minutes", "0.1")
        self.assertEqual(sections[FAILING], [])
        self.assertIn("- scripts/harness/test_a.py", sections[TOO_SLOW])
        self.assert_only_in(sections, "not tried", "add-entry.py:2: ")

    def test_another_test_can_notice_a_change_when_one_is_too_slow(self):
        slow = loading_test("add-entry.py", "import time", "time.sleep(60)")
        head = {"test_a.py": slow, "test_b.py": NOTICING_TEST}
        sections = self.check_entry(head, "--minutes", "0.5")
        self.assert_only_in(sections, "noticed", "(scripts/harness/test_b.py)")
        self.assertEqual(sections[TOO_SLOW], ["- scripts/harness/test_a.py"])


if __name__ == "__main__":
    unittest.main()
