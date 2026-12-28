import runpy
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
PLACEHOLDER_ERRORS = runpy.run_path(str(HARNESS / "spec-placeholder-rules.py"))[
    "find_placeholder_errors"
]


def errors_for(*lines):
    return list(PLACEHOLDER_ERRORS([(line, False) for line in lines]))


class SpecPlaceholderRulesTests(unittest.TestCase):
    def test_plain_placeholder_outside_code_fails(self):
        self.assertEqual(
            errors_for("Base commit: <commit-hash>"), ["unfilled placeholder: <commit-hash>"]
        )

    def test_quoted_placeholder_inside_sentence_fails(self):
        self.assertEqual(
            errors_for("- Quote `quality-gate.py` exit `<n>`"), ["unfilled placeholder: <n>"]
        )

    def test_backticked_list_item_value_fails(self):
        self.assertEqual(errors_for("- `<path/to/file>`"), ["unfilled placeholder: <path/to/file>"])

    def test_backticked_field_value_fails(self):
        self.assertEqual(
            errors_for("Base commit: `<commit-hash>`"), ["unfilled placeholder: <commit-hash>"]
        )

    def test_unmatched_backtick_run_does_not_hide_placeholder(self):
        self.assertEqual(errors_for("``` x <n>``"), ["unfilled placeholder: <n>"])

    def test_backticked_ordered_list_item_value_fails(self):
        self.assertEqual(
            errors_for("1. `<path/to/file>`"), ["unfilled placeholder: <path/to/file>"]
        )

    def test_backticked_bold_label_value_fails(self):
        self.assertEqual(
            errors_for("- **Base commit:** `<commit-hash>`"),
            ["unfilled placeholder: <commit-hash>"],
        )

    def test_backticked_bold_label_with_colon_outside_fails(self):
        self.assertEqual(
            errors_for("- **Base commit**: `<commit-hash>`"),
            ["unfilled placeholder: <commit-hash>"],
        )

    def test_bold_label_tbd_with_reason_passes(self):
        self.assertEqual(errors_for("- **Base commit:** TBD: reason"), [])

    def test_bold_label_bare_tbd_fails(self):
        self.assertEqual(
            errors_for("- **Base commit:** TBD:"),
            ["invalid TBD: - **Base commit:** TBD:"],
        )

    def test_bold_label_tbd_with_colon_outside_bold_and_reason_passes(self):
        self.assertEqual(errors_for("- **Base commit**: TBD: reason"), [])

    def test_quoted_placeholder_in_prose_span_fails(self):
        self.assertEqual(
            errors_for("Quote `quality-gate.py` exit `<n>` in the report."),
            ["unfilled placeholder: <n>"],
        )

    def test_backticked_whole_value_tbd_without_valid_reason_fails(self):
        lines = [
            "- **Base commit:** `TBD`",
            "- Base commit: `TBD`",
            "- Base commit: ``TBD``",
            "- `TBD`",
            "- **Goal:** `TBD`",
            "- **Goal:** `TBD: reason`",
            "- **Base commit:** `TBD:`",
            "- Branch: `tbd: reason`",
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [f"invalid TBD: {line}"])

    def test_backticked_whole_value_tbd_with_reason_under_base_commit_or_branch_passes(self):
        for line in ("- **Base commit**: `TBD: reason`", "- Branch: `TBD: reason`"):
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [])

    def test_tbd_span_inside_sentence_fails(self):
        self.assertEqual(
            errors_for("- Goal: see `TBD` later"), ["invalid TBD: - Goal: see `TBD` later"]
        )

    def test_tbd_in_partial_code_span_fails_like_plain_text(self):
        lines = [
            "- Base commit: `TBD`.",
            "- Base commit: **`TBD`**",
            "- Base commit (`develop`): `TBD`",
            "| Base commit | `TBD` |",
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [f"invalid TBD: {line}"])
                plain = line.replace("`", "")
                self.assertEqual(errors_for(plain), [f"invalid TBD: {plain}"])

    def test_placeholder_in_partial_or_bare_code_span_fails(self):
        for line in ("- Base commit: `<commit-hash>`.", "`<commit-hash>`"):
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), ["unfilled placeholder: <commit-hash>"])

    def test_code_span_without_placeholder_or_tbd_passes(self):
        self.assertEqual(errors_for("- Run `python3 scripts/harness/spec-check.py` first."), [])

    def test_tbd_with_reason_in_code_span_after_base_commit_passes(self):
        self.assertEqual(errors_for("- Base commit: `TBD: reason`"), [])

    def test_fenced_line_with_tbd_and_placeholder_passes(self):
        self.assertEqual(list(PLACEHOLDER_ERRORS([("- Base commit: TBD <commit-hash>", True)])), [])

    def test_command_template_in_prose_fails(self):
        lines = [
            ("Run `quality-gate.py` exit `<n>` in a sentence.", "<n>"),
            ("- Run `orca worktree rm --worktree path:<path>` after the merge.", "<path>"),
            ("- `git push origin --delete <branch>` removes the remote branch", "<branch>"),
            ("| Cleanup | run `git branch -D <name>` last |", "<name>"),
        ]
        for line, placeholder in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [f"unfilled placeholder: {placeholder}"])

    def test_label_value_mixing_prose_and_spans_fails(self):
        lines = [
            ("- Gate check: `quality-gate.py` exit `<n>`", "<n>"),
            (
                "- builtins that assign a variable from input: `readarray -t HOME <<< <parent>`, `read`",
                "<parent>",
            ),
        ]
        for line, placeholder in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), [f"unfilled placeholder: {placeholder}"])

    def test_label_value_that_is_one_bold_span_with_trailing_punctuation_fails(self):
        self.assertEqual(
            errors_for("- Base commit: **`<commit-hash>`**."),
            ["unfilled placeholder: <commit-hash>"],
        )

    def test_placeholder_in_table_cell_value_fails(self):
        self.assertEqual(
            errors_for("| Base commit | `<commit-hash>` |"), ["unfilled placeholder: <commit-hash>"]
        )

    def test_label_containing_code_span_with_whole_span_value_fails(self):
        lines = [
            "- Base commit (`develop`): `<commit-hash>`",
            "- Base commit (`develop`): **`<commit-hash>`**",
            "- Base commit (`main` or `develop`): `<commit-hash>`.",
            "- Field `a:b`: `<commit-hash>`",
        ]
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(errors_for(line), ["unfilled placeholder: <commit-hash>"])

    def test_placeholder_in_label_span_with_prose_value_fails(self):
        line = "5. Update the body (`gh pr edit 43 --body-file <file>`) so it states: the fixes"
        self.assertEqual(errors_for(line), ["unfilled placeholder: <file>"])

    def test_rules_module_is_listed_as_guarded_harness(self):
        guarded = runpy.run_path(str(HARNESS / "protected-paths.py"))["GUARDED_HARNESS"]
        self.assertIn("spec-placeholder-rules.py", guarded)


if __name__ == "__main__":
    unittest.main()
