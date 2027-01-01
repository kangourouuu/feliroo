import tomllib
import unittest
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"
EXPECTED = {
    "run": {
        "source": ["scripts", "backend"],
        "omit": ["*/test_*.py", "*-test-support.py", "*/fixtures/*"],
        "parallel": True,
        "patch": ["subprocess"],
    },
    "report": {"include_namespace_packages": True, "precision": 2},
}


def coverage_settings(text: str) -> dict[str, object]:
    return tomllib.loads(text).get("tool", {}).get("coverage", {})


class CoverageSettingsTest(unittest.TestCase):
    def setUp(self):
        self.text = PYPROJECT.read_text(encoding="utf-8")

    def assert_change_is_noticed(self, old: str, new: str) -> None:
        self.assertIn(old, self.text)
        self.assertNotEqual(EXPECTED, coverage_settings(self.text.replace(old, new, 1)))

    def test_settings_measure_every_script_and_leave_out_only_tests_and_fixtures(self):
        self.assertEqual(EXPECTED, coverage_settings(self.text))

    def test_removing_the_count_of_files_nobody_imports_is_noticed(self):
        self.assert_change_is_noticed("include_namespace_packages = true\n", "")

    def test_turning_off_the_count_of_files_nobody_imports_is_noticed(self):
        self.assert_change_is_noticed(
            "include_namespace_packages = true", "include_namespace_packages = false"
        )

    def test_removing_the_measurement_of_subprocesses_is_noticed(self):
        self.assert_change_is_noticed('patch = ["subprocess"]\n', "")

    def test_rounding_a_total_just_under_the_minimum_up_to_it_is_noticed(self):
        self.assert_change_is_noticed("precision = 2\n", "")

    def test_leaving_out_one_more_script_is_noticed(self):
        self.assert_change_is_noticed("omit = [", 'omit = ["*/quality-gate.py", ')


if __name__ == "__main__":
    unittest.main()
