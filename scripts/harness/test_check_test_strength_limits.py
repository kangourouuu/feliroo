import os
import runpy
import subprocess  # nosec B404
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

HARNESS = Path(__file__).resolve().parent
SUPPORT = runpy.run_path(str(HARNESS / "check-test-strength-test-support.py"))
StrengthTestCase: Any = SUPPORT["StrengthTestCase"]
commit, make_repo = SUPPORT["commit"], SUPPORT["make_repo"]
read_sections, run_check = SUPPORT["read_sections"], SUPPORT["run_check"]
NOTHING_TO_CHECK = "no Python code to check\n"
UNTESTED = "def report(names):\n    print(names)\n"
LOADS_ENTRIES = """import runpy
from pathlib import Path

add = runpy.run_path(str(Path(__file__).with_name("add-entries.py")))["add"]
"""


def add_entries(numbers):
    return "def add(log):\n" + "".join(f"    log.append({number})\n" for number in numbers)


class LimitsTest(StrengthTestCase):
    def setUp(self):
        entries = {"add-entries.py": add_entries(range(10))}
        self.repo = make_repo(self.make_folder(), {}, entries)

    def tried_lines(self, *args):
        found = read_sections(run_check(self.repo, *args))["no test selected"]
        return sorted(int(line.split(":")[1]) for line in found)

    def test_the_limit_leaves_the_other_lines_not_tried(self):
        report = run_check(self.repo, "--limit", "3")
        self.assertEqual(len(read_sections(report)["no test selected"]), 3)
        self.assertIn("not tried: 7", report.splitlines())

    def test_ten_changes_are_tried_without_an_option(self):
        commit(self.repo, {"add-more.py": add_entries(range(10))})
        self.assertIn("not tried: 10", run_check(self.repo).splitlines())

    def test_a_rerun_of_the_same_commit_picks_the_same_lines(self):
        first = self.tried_lines("--limit", "3")
        self.assertEqual(first, self.tried_lines("--limit", "3"))
        self.assertNotEqual(first, [2, 3, 4])

    def test_another_head_commit_picks_other_lines(self):
        first = self.tried_lines("--limit", "3")
        commit(self.repo, {"notes.md": "text\n"})
        self.assertNotEqual(first, self.tried_lines("--limit", "3"))

    def test_no_time_left_gives_not_tried(self):
        tested = SUPPORT["loading_test"]("add-entries.py", "pass")
        commit(self.repo, {"test_add_entries.py": tested})
        report = run_check(self.repo, "--minutes", "0")
        self.assertEqual(read_sections(report)["unnoticed"], [])
        self.assertIn("not tried: 10", report.splitlines())


class ComparedCommitsTest(StrengthTestCase):
    def test_a_change_without_python_ends_at_once(self):
        base = {"add-entries.py": add_entries(range(3))}
        repo = make_repo(self.make_folder(), base, {"notes.md": "text\n"})
        self.assertEqual(run_check(repo), NOTHING_TO_CHECK)

    def test_only_changed_lines_are_tried(self):
        base = {"add-entries.py": add_entries([1, 2, 3])}
        repo = make_repo(self.make_folder(), base, {"add-entries.py": add_entries([1, 20, 3])})
        found = read_sections(run_check(repo))["no test selected"]
        self.assertEqual(len(found), 1, found)
        self.assertIn("add-entries.py:3:", found[0])

    def test_a_changed_line_inside_a_longer_call_is_tried(self):
        base = {"add-entries.py": "def add(log):\n    log.extend(\n        [1],\n    )\n"}
        head = {"add-entries.py": "def add(log):\n    log.extend(\n        [2],\n    )\n"}
        found = read_sections(run_check(make_repo(self.make_folder(), base, head)))
        self.assert_only_in(found, "no test selected", "add-entries.py:3: ")

    def test_a_renamed_file_keeps_its_unchanged_lines_out(self):
        base = {"add-entries.py": add_entries(range(20))}
        repo = make_repo(self.make_folder(), base, {"fill-log.py": add_entries(range(21))})
        (repo / "scripts" / "harness" / "add-entries.py").unlink()
        commit(repo, {})
        found = read_sections(run_check(repo))["no test selected"]
        self.assertEqual(len(found), 1, found)
        self.assertIn("fill-log.py:22:", found[0])

    def test_a_named_base_replaces_develop(self):
        repo = make_repo(self.make_folder(), {}, {"untested.py": UNTESTED})
        commit(repo, {"notes.md": "text\n"})
        self.assertIn("untested.py:2:", run_check(repo))
        self.assertEqual(run_check(repo, "--base", "HEAD~1"), NOTHING_TO_CHECK)

    def test_variables_of_a_git_hook_or_a_workflow_step_are_not_passed_on(self):
        names = ("GIT_DIR", "GITHUB_ENV")
        body = ("import os", f"self.assertEqual([n for n in {names} if n in os.environ], [])")
        head = {
            "add-entries.py": add_entries([1]),
            "test_add_entries.py": SUPPORT["loading_test"]("add-entries.py", *body),
        }
        repo = make_repo(self.make_folder(), {}, head)
        with mock.patch.dict(os.environ, dict.fromkeys(names, str(repo / "missing"))):
            sections = read_sections(run_check(repo))
        self.assert_only_in(sections, "unnoticed", "add-entries.py:2: ")

    def test_changed_tests_run_before_the_others(self):
        body = ("log = []", 'SCRIPT["add"](log)', "self.assertEqual(log, [2])")
        base = {
            "add-entries.py": add_entries([1]),
            "test_add_entries.py": SUPPORT["loading_test"]("add-entries.py", *body),
        }
        head = {
            "add-entries.py": add_entries([2]),
            "show-page.py": LOADS_ENTRIES,
            "test_show_page.py": SUPPORT["loading_test"]("show-page.py", *body),
        }
        sections = read_sections(run_check(make_repo(self.make_folder(), base, head)))
        self.assert_only_in(sections, "noticed", "(scripts/harness/test_show_page.py)")

    def test_lines_are_listed_in_the_order_of_the_file(self):
        entries = {"add-entries.py": add_entries(range(10))}
        found = read_sections(run_check(make_repo(self.make_folder(), {}, entries)))
        lines = [int(entry.split(":")[1]) for entry in found["no test selected"]]
        self.assertEqual(lines, list(range(2, 12)))

    def test_a_symlinked_script_is_not_changed_through_its_link(self):
        repo = make_repo(self.make_folder(), {}, {"untested.py": UNTESTED})
        target = repo / "target.txt"
        target.write_text("untested.py", encoding="utf-8")
        blob = SUPPORT["git"](repo, "hash-object", "-w", "target.txt").strip()
        entry = f"120000,{blob},scripts/harness/linked.py"
        SUPPORT["git"](repo, "update-index", "--add", "--cacheinfo", entry)
        SUPPORT["git"](repo, "commit", "--quiet", "--message", "Add a link")
        sections = read_sections(run_check(repo))
        self.assert_only_in(sections, "changed files with no line to try", "linked.py")

    def test_a_script_in_another_encoding_is_read(self):
        base = "# coding: latin-1\nNAME = 'caf\u00e9'\n"
        repo = make_repo(self.make_folder(), {"untested.py": UNTESTED}, {})
        path = repo / "scripts" / "harness" / "show-name.py"
        path.write_bytes(base.encode("latin-1"))
        commit(repo, {})
        path.write_bytes(base.replace("caf", "Caf").encode("latin-1") + b"print(NAME)\n")
        commit(repo, {})
        sections = read_sections(run_check(repo, "--base", "HEAD~1"))
        self.assert_only_in(sections, "no test selected", "show-name.py:3: ")

    def test_a_folder_that_is_still_in_use_is_removed_later(self):
        folder = mock.Mock()
        folder.cleanup.side_effect = [PermissionError, PermissionError, None]
        with mock.patch.object(time, "sleep") as sleep:
            SUPPORT["SCRIPT"]["remove_folder"](folder)
        self.assertEqual((folder.cleanup.call_count, sleep.call_count), (3, 2))

    def test_a_missing_base_is_a_crash_and_not_a_result(self):
        repo = make_repo(self.make_folder(), {}, {"untested.py": UNTESTED})
        with self.assertRaises(subprocess.CalledProcessError):
            run_check(repo, "--base", "no-such-commit")


if __name__ == "__main__":
    unittest.main()
