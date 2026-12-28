import runpy
import unittest
from pathlib import Path

PLACEHOLDER_ERRORS = runpy.run_path(
    str(Path(__file__).resolve().parent / "spec-placeholder-rules.py")
)["find_placeholder_errors"]


def errors_for(line):
    return list(PLACEHOLDER_ERRORS([(line, False)]))


class SpecPlaceholderTrailingPunctuationAndTbdTests(unittest.TestCase):
    def assert_each_names_commit_hash(self, lines):
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), ["unfilled placeholder: <commit-hash>"])

    def test_labelled_value_with_any_trailing_punctuation_or_symbol_fails(self):
        self.assert_each_names_commit_hash(
            [
                "- Base commit: `<commit-hash>`]",
                "- Base commit: `<commit-hash>`'",
                '- Base commit: `<commit-hash>`"',
                "- Base commit: `<commit-hash>`…",
                "- Base commit: `<commit-hash>`-",
                "- Base commit: `<commit-hash>`/",
                "- Base commit: `<commit-hash>`}",
                "- Base commit: `<commit-hash>`>",
                "- Base commit: `<commit-hash>`~",
                "- Base commit: `<commit-hash>`。",
                "- Base commit: `<commit-hash>`).",
                "- Base commit: `<commit-hash>`.\t",
                "- Base commit: **`<commit-hash>`,**",
                "- Base commit: **`<commit-hash>`;**",
                "- Base commit: **`<commit-hash>`**!",
                "- Base commit: `<commit-hash>`***",
            ]
        )

    def test_formerly_accepted_trailing_forms_fail(self):
        self.assert_each_names_commit_hash(
            [
                "- Base commit: `<commit-hash>`!",
                "- Base commit: `<commit-hash>`:",
                "- Base commit: `<commit-hash>`?",
                "- Base commit: `<commit-hash>`)",
                "- Base commit: **`<commit-hash>`.**",
                "- Base commit: ***`<commit-hash>`***",
                "| Base commit | `<commit-hash>`. |",
                "| Base commit | **`<commit-hash>`**. |",
                "- `<commit-hash>`.",
                "`<commit-hash>`.",
                "- **`<commit-hash>`**.",
            ]
        )

    def test_whole_cell_span_in_blockquoted_table_fails(self):
        self.assert_each_names_commit_hash(["> | Base commit | `<commit-hash>` |"])

    def test_escaped_pipe_inside_span_in_table_sentence_fails(self):
        self.assertEqual(
            errors_for("| Check | run `grep x \\| head <n>` first |"), ["unfilled placeholder: <n>"]
        )

    def test_second_tbd_on_valid_tbd_line_fails(self):
        lines = [
            "- Branch: TBD: reason, Allowed files: TBD",
            "- Branch: TBD: reason; Allowed files: TBD",
            "- Base commit: TBD: TBD",
            "- Branch: TBD: tbd",
            "- Base commit: TBD: TBD later",
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [f"invalid TBD: {line}"])

    def test_single_tbd_with_reason_under_base_commit_passes(self):
        self.assertEqual(errors_for("- Base commit: TBD: waiting for the develop tip"), [])


if __name__ == "__main__":
    unittest.main()
