import ast
import runpy
import time
import unittest
from pathlib import Path
from typing import Any

HARNESS = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS / "check-test-strength-test-support.py"))
StrengthTestCase: Any = SUPPORT["StrengthTestCase"]
commit, loading_test = SUPPORT["commit"], SUPPORT["loading_test"]
make_repo, read_sections = SUPPORT["make_repo"], SUPPORT["read_sections"]
run_check, SCRIPT = SUPPORT["run_check"], SUPPORT["SCRIPT"]
PICK = "def pick(a, b):\n    return [x for x in a if x > 1] if b else []\n"
COMMAND = """import sys


def main():
    return 0


if __name__ == "__main__":
    sys.exit(main())
"""
LATIN = "# coding: latin-1\ndef add(log):\n    log.append('caféé')\n    return log\n"


class ChangesTest(StrengthTestCase):
    def test_a_line_with_one_tried_and_one_untried_change_shows_both(self):
        repo = make_repo(self.make_folder(), {}, {"pick-items.py": PICK})
        sections = read_sections(run_check(repo, "--limit", "1"))
        tried, untried = sections["no test selected"], sections["not tried"]
        self.assertEqual((len(tried), len(untried)), (1, 1), sections)
        shown = "\n".join([*tried, *untried])
        self.assertIn("pick-items.py:2: invert x > 1", shown)
        self.assertIn("pick-items.py:2: invert b", shown)

    def test_the_main_line_of_a_script_is_not_inverted(self):
        for main_line in ('__name__ == "__main__"', "'__main__' == __name__"):
            with self.subTest(main_line=main_line):
                script = COMMAND.replace('__name__ == "__main__"', main_line)
                head = {"run-page.py": script, "test_page.py": loading_test("run-page.py", "pass")}
                report = run_check(make_repo(self.make_folder(), {}, head))
                self.assertNotIn("run-page.py:8:", report)
                self.assert_only_in(read_sections(report), "unnoticed", "run-page.py:9: ")

    def test_the_right_part_is_replaced_in_another_encoding(self):
        test = loading_test("add-entry.py", "pass")
        repo = make_repo(self.make_folder(), {}, {"test_add_entry.py": test})
        path = repo / "scripts" / "harness" / "add-entry.py"
        path.write_bytes(LATIN.encode("latin-1"))
        commit(repo, {})
        sections = read_sections(run_check(repo))
        self.assert_only_in(sections, "unnoticed", "add-entry.py:3: delete log.append('caf")

    def test_every_other_byte_is_kept(self):
        for encoding, newline in (("latin-1", "\n"), ("utf-8", "\r\n"), ("utf-8-sig", "\n")):
            with self.subTest(encoding=encoding, newline=newline):
                plain = encoding.removesuffix("-sig")
                text = LATIN.replace("latin-1", plain).replace("\n", newline)
                source = text.encode(encoding)
                (change,) = SCRIPT["find_changes"]("add-entry.py", source, None)
                expected = source.replace("log.append('caféé')".encode(plain), b"pass")
                self.assertEqual(change.content, expected)
                ast.parse(change.content)

    def test_a_changed_file_that_is_not_valid_python_is_never_noticed(self):
        copy = self.make_folder() / "copy"
        copy.mkdir()
        test = loading_test("add-entry.py", "pass")
        SUPPORT["write_files"](copy, {"add-entry.py": LATIN, "test_a.py": test})
        trial = SCRIPT["trials"]["Trial"](
            "scripts/harness/add-entry.py", b"def (", ["scripts/harness/test_a.py"]
        )
        result = SCRIPT["trials"]["try_changes"](copy, [trial], 1, time.monotonic() + 60)
        self.assertEqual([outcome.result for outcome in result[0]], ["not valid"])


if __name__ == "__main__":
    unittest.main()
