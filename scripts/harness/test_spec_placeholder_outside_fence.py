import runpy
import unittest
from pathlib import Path

PLACEHOLDER_ERRORS = runpy.run_path(
    str(Path(__file__).resolve().parent / "spec-placeholder-rules.py")
)["find_placeholder_errors"]


def errors_for(line, in_fence=False):
    return list(PLACEHOLDER_ERRORS([(line, in_fence)]))


class SpecPlaceholderOutsideFenceTests(unittest.TestCase):
    def test_placeholder_in_sentence_span_fails(self):
        line = "Run `quality-gate.py` with exit `<n>` after it."
        self.assertEqual(errors_for(line), ["unfilled placeholder: <n>"])

    def test_placeholder_in_labelled_prose_value_fails(self):
        line = "- Gate check: `quality-gate.py` exit `<n>`"
        self.assertEqual(errors_for(line), ["unfilled placeholder: <n>"])

    def test_placeholder_in_fenced_block_passes(self):
        self.assertEqual(errors_for("- Base commit: `<commit-hash>` <n>", in_fence=True), [])

    def test_placeholder_as_labelled_span_value_fails(self):
        line = "- Base commit: `<commit-hash>`"
        self.assertEqual(errors_for(line), ["unfilled placeholder: <commit-hash>"])

    def test_placeholder_in_blockquoted_table_cell_fails(self):
        line = "> | Base commit | `<commit-hash>` |"
        self.assertEqual(errors_for(line), ["unfilled placeholder: <commit-hash>"])

    def test_placeholder_in_label_table_sentence_or_blockquote_fails(self):
        lines = [
            ("- Update the body (`gh pr edit 43 --body-file <file>`): done", "<file>"),
            ("| Cleanup | run `git branch -D <name>` last |", "<name>"),
            ("> Run `git push origin <branch>` after the review.", "<branch>"),
            ("- See https://example.com/x `<n>` for details", "<n>"),
        ]
        for line, placeholder in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [f"unfilled placeholder: {placeholder}"])

    def test_tbd_label_with_reason_passes(self):
        self.assertEqual(errors_for("- Base commit: TBD: waiting for the develop tip"), [])

    def test_tbd_label_with_placeholder_reason_fails_on_placeholder(self):
        line = "- Base commit: TBD: <reason>"
        self.assertEqual(errors_for(line), ["unfilled placeholder: <reason>"])

    def test_second_tbd_after_tbd_label_fails(self):
        line = "- Branch: TBD: reason, Allowed files: TBD"
        self.assertEqual(errors_for(line), [f"invalid TBD: {line}"])

    def test_tbd_in_sentence_span_fails(self):
        self.assertEqual(errors_for("see `TBD` later"), ["invalid TBD: see `TBD` later"])

    def test_plain_placeholder_outside_backticks_fails(self):
        self.assertEqual(errors_for("Use <name> here."), ["unfilled placeholder: <name>"])

    def test_tbd_inside_a_longer_word_passes(self):
        lines = [
            "- scripts/harness/test_spec_placeholder_trailing_punctuation_and_tbd.py",
            "Check the stbd side.",
            "Use the tbdx flag.",
            "Check `tbd_count` in the rules.",
            "- Base commit: TBD: waiting for test_spec_placeholder_trailing_punctuation_and_tbd.py",
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [])

    def test_standalone_tbd_word_fails_and_exempt_label_passes(self):
        for line in ("TBD", "- Goal: TBD.", "- Allowed files: tbd"):
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [f"invalid TBD: {line}"])
        self.assertEqual(errors_for("- Branch: TBD: waiting for the develop tip"), [])


if __name__ == "__main__":
    unittest.main()
