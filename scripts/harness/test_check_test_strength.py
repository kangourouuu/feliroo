import runpy
import tempfile
import unittest
from pathlib import Path
from typing import Any

HARNESS = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS / "check-test-strength-test-support.py"))
StrengthTestCase: Any = SUPPORT["StrengthTestCase"]
loading_test, make_repo = SUPPORT["loading_test"], SUPPORT["make_repo"]
read_sections, run_check = SUPPORT["read_sections"], SUPPORT["run_check"]

RULES = """def find_errors(names, log):
    errors = []
    count = len(names)
    log.append("started")
    errors += find_empty(names)
    errors += find_spaces(names)
    log.extend(
        names,
    )
    if count > 2:
        errors.append("too many")
    label = "none" if not names else "some"
    log.append(label)
    return errors


def find_empty(names):
    return ["empty" for name in names if name == ""]


def find_spaces(names):
    return ["space" for name in names if " " in name]
"""
RULES_TEST = loading_test(
    "read-rules.py",
    "log = []",
    'self.assertEqual(SCRIPT["find_errors"](["", "b", "c"], log), ["empty", "too many"])',
    'self.assertIn("b", log)',
    'self.assertIn("some", log)',
)
ADD_ENTRY = "def add(log):\n    log.append(1)\n"
LOADS_ADD_ENTRY = """import runpy
from pathlib import Path

add = runpy.run_path(str(Path(__file__).with_name("add-entry.py")))["add"]
"""
OLDER_TEST = loading_test(
    "show-page.py", "log = []", 'SCRIPT["add"](log)', "self.assertEqual(log, [1])"
)
UNTESTED = "def report(names):\n    print(names)\n"
FAILING_TEST = loading_test("half-tested.py", 'self.fail("always")')
HALF_TESTED = "def save(log):\n    log.append(1)\n"
PASSING_TEST = loading_test("half-tested.py", 'self.assertIn("save", SCRIPT)')
ONLY_BROKEN = "def load(log):\n    log.append(2)\n"
ONLY_BROKEN_TEST = loading_test("only-broken.py", 'self.fail("always")')


class ResultsTest(StrengthTestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        base = {"show-page.py": ADD_ENTRY, "test_show_page.py": OLDER_TEST}
        head = {
            "read-rules.py": RULES,
            "test_read_rules.py": RULES_TEST,
            "show-page.py": LOADS_ADD_ENTRY,
            "add-entry.py": ADD_ENTRY,
            "untested.py": UNTESTED,
            "half-tested.py": HALF_TESTED,
            "test_half_failing.py": FAILING_TEST,
            "test_half_passing.py": PASSING_TEST,
            "only-broken.py": ONLY_BROKEN,
            "test_only_broken.py": ONLY_BROKEN_TEST,
            "constants.py": "LIMIT = 3\n",
            "broken.py": "def broken(:\n",
            "fixtures/sample.py": "print(1)\n",
            "sample-test-support.py": "print(1)\n",
        }
        cls.repo = make_repo(Path(temp.name).resolve(), base, head)
        cls.report = run_check(cls.repo, "--limit", "100")
        cls.sections = read_sections(cls.report)

    def assert_result(self, expected, name, line):
        self.assert_only_in(self.sections, expected, f"scripts/harness/{name}:{line}: ")

    def test_a_deleted_call_that_the_loaded_test_does_not_check_is_unnoticed(self):
        self.assert_result("unnoticed", "read-rules.py", 4)

    def test_a_deleted_call_that_a_test_checks_is_noticed(self):
        self.assert_result("noticed", "read-rules.py", 7)

    def test_a_deleted_augmented_assignment_that_a_test_checks_is_noticed(self):
        self.assert_result("noticed", "read-rules.py", 5)

    def test_a_deleted_augmented_assignment_that_no_test_checks_is_unnoticed(self):
        self.assert_result("unnoticed", "read-rules.py", 6)

    def test_inverted_conditions_are_tried(self):
        for line in (10, 12, 18):
            with self.subTest(line=line):
                self.assert_result("noticed", "read-rules.py", line)

    def test_a_plain_assignment_is_never_deleted(self):
        for line in (2, 3):
            with self.subTest(line=line):
                self.assertNotIn(f"read-rules.py:{line}:", self.report)

    def test_a_noticed_change_names_the_test_that_noticed_it(self):
        noticed = [line for line in self.sections["noticed"] if "read-rules.py:5:" in line]
        self.assertEqual(len(noticed), 1)
        self.assertIn("scripts/harness/test_read_rules.py", noticed[0])

    def test_a_moved_line_that_an_older_test_covers_is_noticed(self):
        self.assert_result("noticed", "add-entry.py", 2)

    def test_a_call_in_a_script_that_no_test_reaches_has_no_test_selected(self):
        self.assert_result("no test selected", "untested.py", 2)

    def test_a_test_that_already_fails_does_not_count_as_noticing(self):
        self.assert_result("unnoticed", "half-tested.py", 2)

    def test_tests_that_already_fail_are_named(self):
        left_out = "\n".join(self.sections["tests left out because they fail without a change"])
        self.assertIn("scripts/harness/test_half_failing.py", left_out)
        self.assertIn("scripts/harness/test_only_broken.py", left_out)
        self.assertNotIn("scripts/harness/test_half_passing.py", left_out)

    def test_a_line_that_only_a_failing_test_reaches_is_not_valid(self):
        self.assert_result("not valid", "only-broken.py", 2)

    def test_changed_files_without_a_line_to_try_are_named(self):
        self.assertEqual(
            self.sections["changed files with no line to try"],
            [f"- scripts/harness/{name}.py" for name in ("broken", "constants", "show-page")],
        )

    def test_tests_fixtures_and_support_files_are_not_changed(self):
        for name in ("sample.py:", "sample-test-support.py:", "test_read_rules.py:"):
            with self.subTest(name=name):
                self.assertNotIn(name, self.report)

    def test_the_report_starts_with_the_lines_that_need_an_answer(self):
        self.assertEqual(list(self.sections)[:2], ["no test selected", "unnoticed"])

    def test_nothing_is_left_untried_below_the_limit(self):
        self.assertIn("not tried: 0", self.report.splitlines())


if __name__ == "__main__":
    unittest.main()
