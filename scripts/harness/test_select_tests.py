import contextlib
import io
import runpy
import tempfile
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
SELECT = runpy.run_path(str(HARNESS / "select-tests.py"))
LOADS_RULES = 'import runpy\n\nRULES = runpy.run_path(str(HERE / "read-rules.py"))\n'


class SelectTestsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def select(self, files, script="scripts/harness/read-rules.py"):
        for name, content in {"read-rules.py": "", **files}.items():
            path = self.root / "scripts" / "harness" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        tests = SELECT["select_tests"](SELECT["build_links"](self.root), script)
        return [test.removeprefix("scripts/harness/") for test in tests]

    def assert_linked(self, linked, *sources):
        for source in sources:
            with self.subTest(source=source):
                self.assertEqual(
                    self.select({"test_rules.py": source}), ["test_rules.py"] if linked else []
                )

    def test_a_script_named_alone_in_a_string_is_linked(self):
        self.assert_linked(True, LOADS_RULES, 'load("read-rules")\n', 'NAME = "read-rules.py"\n')

    def test_a_script_that_nothing_names_has_no_tests(self):
        self.assert_linked(False, "import unittest\n", 'load("read-other-rules")\n')

    def test_an_imported_script_is_linked(self):
        files = {"tools.py": ""}
        for source in ("import tools\n", "from tools import main\n", "from harness import tools\n"):
            with self.subTest(source=source):
                tests = self.select({**files, "test_tools.py": source}, "scripts/harness/tools.py")
                self.assertEqual(tests, ["test_tools.py"])

    def test_a_module_loaded_by_an_f_string_path_selects_the_tests_of_its_loader(self):
        files = {
            "check-page.py": 'R = runpy.run_path(f"{ROOT}/scripts/harness/read-rules.py")\n',
            "test_check_page.py": 'CHECK = runpy.run_path(str(HERE / "check-page.py"))\n',
        }
        self.assertEqual(self.select(files), ["test_check_page.py"])

    def test_a_path_passed_to_a_loader_or_joined_to_a_path_is_linked(self):
        self.assert_linked(
            True,
            'runpy.run_path("scripts/harness/read-rules.py")\n',
            'runpy.run_path(str(ROOT / "scripts/harness/read-rules.py"))\n',
            'util.spec_from_file_location("rules", f"{ROOT}/harness/read-rules.py")\n',
            'PAGE = ROOT / "scripts/harness/read-rules.py"\n',
            'PAGE = ROOT.joinpath("scripts/harness/read-rules.py")\n',
        )

    def test_a_path_inside_a_command_line_or_a_longer_text_is_not_linked(self):
        self.assert_linked(
            False,
            'run(f"python3 {ROOT}/scripts/harness/read-rules.py")\n',
            'run(["python3", f"{ROOT}/scripts/harness/read-rules.py"])\n',
            'run("python3 scripts/harness/read-rules.py")\n',
            'HELP = "see read-rules.py"\n',
            'NAME = f"{PREFIX}read-rules.py"\n',
        )

    def test_a_name_in_a_list_of_more_than_three_items_selects_nothing(self):
        self.assert_linked(
            False,
            'NAMES = ["read-rules.py", "b.py", "c.py", "d.py"]\n',
            'NAMES = ("read-rules.py", "b.py", "c.py", "d.py")\n',
            'NAMES = {"read-rules.py", "b.py", "c.py", "d.py"}\n',
            'NAMES = [("read-rules.py", 1), ("b.py", 2), ("c.py", 3), ("d.py", 4)]\n',
        )

    def test_a_name_in_a_list_of_three_items_is_linked(self):
        self.assert_linked(True, 'NAMES = ["read-rules.py", "b.py", "c.py"]\n')

    def test_a_long_list_does_not_hide_the_same_name_outside_it(self):
        self.assert_linked(True, f'{LOADS_RULES}NAMES = ["read-rules.py", "b", "c", "d"]\n')

    def test_a_script_loaded_inside_a_long_list_is_linked(self):
        self.assert_linked(True, 'RULES = [load("read-rules.py"), "b", "c", "d"]\n')

    def test_a_module_reached_only_through_the_guard_selects_the_hook_tests(self):
        fixture = "fixtures/hooks/hook-guard-test-case.py"
        files = {
            "hook-guard.py": 'runpy.run_path(str(HERE / "hook-shell-guards.py"))\n',
            "hook-shell-guards.py": LOADS_RULES,
            fixture: 'GUARD = runpy.run_path(str(HERE / "hook-guard.py"))\n',
            "test_hook_one.py": 'CASE = run_path(str(HOOKS / "hook-guard-test-case.py"))\n',
            "test_hook_two.py": 'CASE = run_path(str(HOOKS / "hook-guard-test-case.py"))\n',
            "test_other.py": "import unittest\n",
        }
        self.assertEqual(self.select(files), ["test_hook_one.py", "test_hook_two.py"])

    def test_tests_linked_directly_come_before_the_rest(self):
        files = {
            "check-page.py": LOADS_RULES,
            "test_a_page.py": 'runpy.run_path(str(HERE / "check-page.py"))\n',
            "test_b_rules.py": LOADS_RULES,
        }
        self.assertEqual(self.select(files), ["test_b_rules.py", "test_a_page.py"])

    def test_scripts_that_load_each_other_do_not_loop(self):
        files = {
            "read-rules.py": 'runpy.run_path(str(HERE / "check-page.py"))\n',
            "check-page.py": LOADS_RULES,
            "test_rules.py": LOADS_RULES,
        }
        self.assertEqual(self.select(files), ["test_rules.py"])

    def test_a_file_that_is_not_valid_python_links_nothing(self):
        files = {"test_broken.py": 'load("read-rules.py"\n', "test_rules.py": LOADS_RULES}
        self.assertEqual(self.select(files), ["test_rules.py"])

    def test_the_command_prints_the_tests_of_the_named_scripts(self):
        self.select({"test_rules.py": LOADS_RULES})
        output = io.StringIO()
        with contextlib.chdir(self.root), contextlib.redirect_stdout(output):
            code = SELECT["main"](["scripts/harness/read-rules.py"])
        self.assertEqual((code, output.getvalue()), (0, "scripts/harness/test_rules.py\n"))


if __name__ == "__main__":
    unittest.main()
