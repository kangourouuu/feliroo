import runpy
import unittest
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
TEMPLATE = HARNESS_DIR.parents[1] / ".github" / "pull_request_template.md"
HEAD, OLD_HEAD = "ab12" * 10, "cd34" * 10
PASS = f"PASS\n\nReviewed commit {HEAD}"
CHANGES = f"CHANGES NEEDED\n\nReviewed commit {HEAD}"
CAUSE = "- **Corrects a defect from PR:**"
REVERTS = "- **Reverts PR:**"
RECORDED = f"{CAUSE} none\n{REVERTS} none\n"


def comment(body, hour=11, association="COLLABORATOR"):
    created = f"2026-12-15T{hour}:00:00Z"
    return {"authorAssociation": association, "createdAt": created, "body": body}


def view(*paths, comments=None, lines=10, **changes):
    files = [{"path": path, "changeType": "MODIFIED"} for path in paths or ["backend/app.py"]]
    facts = {"headRefOid": HEAD, "additions": lines, "deletions": 0, "files": files}
    comments = [comment(PASS)] if comments is None else comments
    return facts | {"changedFiles": len(files), "comments": comments} | changes


def listed(number, body=RECORDED):
    return {"number": number, "mergedAt": f"2026-12-15T12:{number:02d}:00Z", "body": body}


class Measures(unittest.TestCase):
    def setUp(self):
        self.mod = runpy.run_path(str(HARNESS_DIR / "pr-measures.py"))

    def rows(self, *bodies, **views):
        merged = [listed(number, body) for number, body in enumerate(bodies, start=1)]
        return self.mod["build_rows"](merged, {pr["number"]: view(**views) for pr in merged})

    def row(self, body=RECORDED, **changes):
        return self.mod["build_rows"]([listed(1, body)], {1: view(**changes)})[0]

    def groups(self, rows):
        return {group["group"]: group for group in self.mod["summarize"](rows)}


class ClassTests(Measures):
    def assert_class(self, expected, *paths, **changes):
        self.assertEqual(self.mod["change_class"](view(*paths, **changes)), expected, paths)

    def test_the_first_matching_class_wins(self):
        self.assert_class("guardrail", "plans/a/plan.md", "AGENTS.md")
        self.assert_class("plans", "plans/a/plan.md", "plans/a/check.py")
        self.assert_class("product docs and data", "README.md", "data/sources.yaml")
        self.assert_class("product code", "README.md", "backend/app.py")

    def test_a_harness_change_of_one_line_is_not_in_a_product_class(self):
        self.assert_class("guardrail", "scripts/harness/spec-check.py", lines=1)

    def test_a_renamed_file_is_guardrail(self):
        files = [{"path": "docs/notes.md", "changeType": "RENAMED"}]
        self.assert_class("guardrail", files=files)

    def test_an_incomplete_file_list_is_guardrail(self):
        self.assert_class("guardrail", "docs/a.md", changedFiles=130)

    def test_a_data_file_named_after_a_city_is_not_docs_and_data(self):
        self.assert_class("product code", "data/snapshots/city-of-sacramento.html")

    def test_docs_over_400_lines_are_not_docs_and_data(self):
        self.assert_class("product docs and data", "docs/a.md", lines=400)
        self.assert_class("product code", "docs/a.md", lines=401)


class VerdictTests(Measures):
    def assert_verdicts(self, comments, approved, rounds):
        row = self.row(comments=comments)
        self.assertEqual((row["approved"], row["rounds"]), (approved, rounds), row)
        self.assertEqual(row["first_pass"], approved and not rounds)
        self.assertEqual(row["clean"], "yes" if approved else "no")

    def test_a_verdict_after_the_merge_is_not_counted(self):
        self.assert_verdicts([comment(PASS), comment(CHANGES, hour=13)], True, 0)
        self.assert_verdicts([comment(PASS, hour=13)], False, 0)

    def test_a_pass_on_an_older_head_is_not_a_pass_on_the_merged_head(self):
        self.assert_verdicts([comment(f"PASS\n\nReviewed commit {OLD_HEAD}")], False, 0)

    def test_a_pass_followed_by_changes_needed_on_the_same_head_is_not_clean(self):
        self.assert_verdicts([comment(CHANGES, hour=11), comment(PASS, hour=10)], False, 1)

    def test_each_changes_needed_verdict_before_a_pass_is_one_round(self):
        heading = comment(f"**CHANGES NEEDED**\n\nReviewed commit {HEAD}", hour=10)
        self.assert_verdicts([comment(CHANGES, hour="09"), heading, comment(PASS)], True, 2)

    def test_a_comment_that_only_quotes_a_verdict_is_not_a_round(self):
        quotes = [
            comment("Fixes pushed for the CHANGES NEEDED review.", hour="09"),
            comment("> CHANGES NEEDED\n\nFixed.", hour="09"),
            comment(CHANGES, hour="09", association="NONE"),
            comment('"CHANGES NEEDED" is fixed.', hour="09"),
            comment("`CHANGES NEEDED` is fixed.", hour="09"),
            comment("> Verdict: CHANGES NEEDED", hour="09"),
        ]
        self.assert_verdicts([*quotes, comment(PASS)], True, 0)

    def test_a_leading_verdict_counts_in_any_case_and_after_a_label(self):
        labelled = ("**Verdict:** changes needed", "Verdict: `CHANGES NEEDED`")
        for body in ("Changes needed", "Verdict: CHANGES NEEDED", *labelled):
            with self.subTest(body=body):
                self.assert_verdicts([comment(body, hour="09"), comment(PASS)], True, 1)
                self.assert_verdicts([comment(PASS, hour="09"), comment(body)], False, 1)


class RecordTests(Measures):
    def test_a_missing_line_is_not_recorded_and_never_zero(self):
        hidden = f"<!--\n{RECORDED}-->\n```\n{RECORDED}```\n"
        for body in ("", None, hidden, f"{CAUSE}\n{REVERTS} none\n", f"{CAUSE} none\n"):
            with self.subTest(body=body):
                row = self.rows(RECORDED, body)[1]
                self.assertEqual(row["clean"], "not recorded")
                self.assertIn(None, (row["corrects"], row["reverts"]))

    def test_filled_lines_are_read_from_the_live_template(self):
        body = TEMPLATE.read_text(encoding="utf-8")
        self.assertEqual(self.row(body)["clean"], "not recorded")
        filled = body.replace(CAUSE, f"{CAUSE} #1").replace(REVERTS, f"{REVERTS} None")
        row = self.rows(RECORDED, filled.replace("\n", "\r\n"))[1]
        self.assertEqual((row["corrects"], row["reverts"]), ([1], []))

    def test_an_empty_template_line_fails_the_template_gate(self):
        gates = runpy.run_path(str(HARNESS_DIR / "check-merge-gates.py"))
        template = TEMPLATE.read_text(encoding="utf-8")
        passed, detail = gates["check_template"](template, template)
        self.assertFalse(passed)
        self.assertIn("Corrects a defect from PR", detail)
        self.assertIn("Reverts PR", detail)

    def test_a_pr_that_names_itself_is_refused(self):
        for label in (CAUSE, REVERTS):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, "#1 names itself"):
                self.row(f"{label} #1")

    def test_a_value_that_is_not_a_number_or_none_is_refused(self):
        for value in ("PR 7", "#7 #8", "#7,", "#7, none", "no"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "#1.*none"):
                self.row(f"{CAUSE} {value}")

    def test_a_separate_paragraph_after_a_filled_line_is_not_read(self):
        for value, text, read in (("none", "Closes #46.", []), ("#12", "Replaces #14.", [12])):
            body = f"{CAUSE} none\n{REVERTS} {value}\n\n{text}\n\n## What changes\n"
            with self.subTest(text=text):
                named = self.mod["named_prs"](20, body)
                self.assertEqual(named, {"corrects": [], "reverts": read})

    def test_a_later_defect_ends_the_count_for_the_pr_that_caused_it(self):
        rows = self.rows(RECORDED, RECORDED, f"{CAUSE} #2\n{REVERTS} none")
        self.assertEqual([row["corrected_by"] for row in rows], [[], [3], []])
        self.assertEqual([row["clean"] for row in rows], ["yes", "no", "yes"])
        group = self.groups(rows)["product code"]
        self.assertEqual((group["escaped"], group["reverted"], group["clean"]), ("1", "0", 1))

    def test_a_revert_is_counted_and_ends_the_count(self):
        rows = self.rows(RECORDED, f"{CAUSE} none\n{REVERTS} #1")
        self.assertEqual(rows[0]["reverted_by"], [2])
        group = self.groups(rows)["all"]
        self.assertEqual((group["escaped"], group["reverted"]), ("0", "1"))

    def test_a_pr_from_before_the_lines_ends_the_count(self):
        group = self.groups(self.rows(RECORDED, "", RECORDED))["product code"]
        self.assertEqual(group["clean"], 1)
        self.assertEqual(group["escaped"], "0 (1 not recorded)")


class SummaryTests(Measures):
    def test_sizes_split_at_100_and_400_lines(self):
        rows = [self.row(lines=lines) for lines in (100, 101, 400, 401)]
        groups = self.groups(rows)
        sizes = ("up to 100 lines", "101 to 400 lines", "over 400 lines")
        self.assertEqual([groups[size]["prs"] for size in sizes], [1, 2, 1])
        self.assertEqual({groups[size]["clean"] for size in sizes}, {"-"})

    def test_an_empty_result_does_not_divide_by_zero(self):
        groups = self.groups([])
        self.assertEqual({group["first_pass"] for group in groups.values()}, {"0/0"})
        self.assertIn("Merged without approval by review: none", self.mod["render"]([]))


if __name__ == "__main__":
    unittest.main()
