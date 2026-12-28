import runpy
import unittest
from pathlib import Path

PLACEHOLDER_ERRORS = runpy.run_path(
    str(Path(__file__).resolve().parent / "spec-placeholder-rules.py")
)["find_placeholder_errors"]


def errors_for(line):
    return list(PLACEHOLDER_ERRORS([(line, False)]))


class SpecPlaceholderLabelFormTests(unittest.TestCase):
    def assert_each_names_commit_hash(self, lines):
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), ["unfilled placeholder: <commit-hash>"])

    def test_label_without_space_after_colon_fails(self):
        self.assert_each_names_commit_hash(
            [
                "- Base commit:`<commit-hash>`",
                "Base commit:`<commit-hash>`",
                "1. Base commit:`<commit-hash>`",
                "- **Base commit:**`<commit-hash>`",
                "- Base commit**:**`<commit-hash>`",
            ]
        )

    def test_bold_label_with_qualifier_or_space_before_colon_fails(self):
        self.assert_each_names_commit_hash(
            [
                "- **Base commit** (`develop`): `<commit-hash>`",
                "- **Base commit** (`main`, `develop`): `<commit-hash>`",
                "- Base commit** : `<commit-hash>`",
            ]
        )

    def test_label_with_multi_backtick_span_fails(self):
        self.assert_each_names_commit_hash(
            [
                "- Base commit (``develop``): `<commit-hash>`",
                "- Base commit (```develop```): `<commit-hash>`",
                "- Base commit (`` `develop` ``): `<commit-hash>`",
                "- Field ``a:b``: `<commit-hash>`",
            ]
        )

    def test_label_forms_already_read_still_fail(self):
        self.assert_each_names_commit_hash(
            [
                "- Base commit:\t`<commit-hash>`",
                "- **Base commit: `<commit-hash>`",
                "- Base commit:** `<commit-hash>`",
                "- Base commit **:** `<commit-hash>`",
            ]
        )

    def test_tbd_with_reason_under_base_commit_still_passes(self):
        self.assertEqual(errors_for("- Base commit: TBD: waiting for the develop tip"), [])


if __name__ == "__main__":
    unittest.main()
