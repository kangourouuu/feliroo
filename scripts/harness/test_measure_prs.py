import contextlib
import io
import json
import re
import runpy
import subprocess  # nosec B404
import unittest
from pathlib import Path
from unittest import mock

HARNESS_DIR = Path(__file__).resolve().parent
FIXTURES = HARNESS_DIR / "fixtures" / "measure-prs"
PAGES = [(FIXTURES / f"merged-page-{page}.jsonl").read_bytes() for page in (1, 2)]
VIEWS = json.loads((FIXTURES / "views.json").read_text(encoding="utf-8"))
CAUSE, REVERTS = "- **Corrects a defect from PR:**", "- **Reverts PR:**"
RECORDED = f"{CAUSE} none\n{REVERTS} none"


def table(output):
    split = [re.split(r"\s{2,}", line) for line in output.splitlines()]
    return {cells[0]: cells[1:] for cells in split}


class GhTests(unittest.TestCase):
    def setUp(self):
        self.main = runpy.run_path(str(HARNESS_DIR / "measure-prs.py"))["main"]
        self.pages = list(PAGES)
        self.views = dict(VIEWS)
        self.failure = ""
        self.calls = []

    def fake_gh(self, command, **options):
        self.calls.append(command)
        if command[1] == "api":
            reply = b"".join(self.pages if "--paginate" in command else self.pages[:1])
        else:
            reply = json.dumps(self.views[command[3]], ensure_ascii=False).encode()
        text = reply.decode(options.get("encoding") or "cp1252")
        return subprocess.CompletedProcess(command, int(bool(self.failure)), text, self.failure)

    def run_main(self, *argv, fake_gh=None):
        output = io.StringIO()
        with (
            mock.patch.object(subprocess, "run", side_effect=fake_gh or self.fake_gh),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
        ):
            return self.main(list(argv)), output.getvalue()

    def viewed(self):
        return sorted(int(command[3]) for command in self.calls if command[1] == "pr")


class CommandLineTests(GhTests):
    def test_table_covers_every_page_of_merged_prs(self):
        code, output = self.run_main()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.viewed(), [10, 11, 12, 13])
        rows = table(output)
        self.assertEqual(rows["all"][:5], ["4", "2/4 (50%)", "1", "1", "1"])
        self.assertEqual(rows["all"][5:7], ["1 (1 not recorded)", "0 (1 not recorded)"])
        self.assertEqual(rows["101 to 400 lines"][:4], ["1", "0/1 (0%)", "1", "1"])
        self.assertEqual(rows["guardrail"][-1], "0")
        self.assertEqual(rows["product docs and data"][-1], "1")
        self.assertIn("Merged without approval by review: #13", output)
        self.assertIn("Most CHANGES NEEDED rounds: #11 1", output)

    def test_json_prints_one_raw_row_for_each_pr(self):
        code, output = self.run_main("--json")
        self.assertEqual(code, 0, output)
        rows = {row["number"]: row for row in json.loads(output)}
        self.assertEqual(sorted(rows), [10, 11, 12, 13])
        self.assertEqual(rows[10]["class"], "guardrail")
        self.assertIsNone(rows[10]["corrects"])
        self.assertEqual(rows[10]["clean"], "not recorded")
        self.assertEqual(rows[11]["corrected_by"], [12])
        self.assertEqual((rows[11]["class"], rows[11]["lines"]), ("product code", 150))
        self.assertEqual((rows[13]["class"], rows[13]["approved"]), ("plans", False))

    def test_a_range_still_sees_a_later_pr_outside_it(self):
        code, output = self.run_main("--from", "11", "--to", "11", "--json")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.viewed(), [11])
        self.assertEqual(json.loads(output)[0]["corrected_by"], [12])

    def test_an_empty_range_prints_an_empty_table(self):
        code, output = self.run_main("--from", "99")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.viewed(), [])
        self.assertIn("0/0", output)

    def test_gh_is_only_read(self):
        self.run_main()
        for command in self.calls:
            self.assertIn(command[1:3], (["pr", "view"], ["api", command[2]]))
            self.assertFalse({"-X", "--method", "-f", "-F", "--input"} & set(command), command)

    def test_a_failed_or_missing_gh_exits_1(self):
        self.failure = "HTTP 502"
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("HTTP 502", output)
        code, output = self.run_main(fake_gh=FileNotFoundError("gh"))
        self.assertEqual(code, 1)
        self.assertIn("cannot measure", output)

    def test_a_pr_that_names_itself_exits_1(self):
        row = {"number": 11, "mergedAt": "2026-12-14T12:00:00Z", "body": "- **Reverts PR:** #11"}
        self.pages = [json.dumps(row).encode()]
        code, output = self.run_main()
        self.assertEqual(code, 1)
        self.assertIn("#11 names itself", output)

    def test_a_bad_range_number_is_a_usage_error(self):
        for argv in (["--from", "0"], ["--to", "-1"], ["--from", "abc"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit) as raised:
                self.run_main(*argv)
            self.assertEqual(raised.exception.code, 2)


class RecordTests(GhTests):
    def history(self, *bodies, views=()):
        rows = []
        for number, body in enumerate(bodies, start=1):
            merged_at = f"2026-12-15T12:{number:02d}:00Z"
            rows.append(json.dumps({"number": number, "mergedAt": merged_at, "body": body}))
        self.pages = ["\n".join(rows).encode()]
        self.views = {str(number): VIEWS["12"] for number in range(1, 4)} | dict(views)

    def printed(self, *argv):
        code, output = self.run_main(*argv)
        self.assertEqual(code, 0, output)
        return output

    def assert_stops(self, expected, *argv):
        code, output = self.run_main(*argv)
        self.assertEqual(code, 1, output)
        self.assertRegex(output, expected)

    def test_text_below_a_label_stops_the_run(self):
        bodies = (
            f"{CAUSE}\n  - #1\n{REVERTS} none",
            f"{CAUSE} none\n{REVERTS}\n\nThe first change.",
            f"{CAUSE}\n```\n#1\n```\n{REVERTS} none",
            f"{CAUSE} #1\n  - #2\n{REVERTS} none",
            f"{CAUSE} #1\n\n  - #2\n{REVERTS} none",
            f"{CAUSE}\n\nSee #1.\n{REVERTS} none",
        )
        for body in bodies:
            with self.subTest(body=body):
                self.history(RECORDED, RECORDED, body)
                self.assert_stops("PR #3: text below '(Corrects a defect from|Reverts) PR'")

    def test_an_empty_label_before_a_heading_is_only_not_recorded(self):
        body = f"{CAUSE}\n<!-- #1 -->\n\n## What changes\n\nFixes #1.\n{REVERTS}\n\n---\n"
        self.history(RECORDED, body)
        row = json.loads(self.printed("--json"))[1]
        self.assertEqual((row["corrects"], row["reverts"]), (None, None))

    def test_each_number_on_a_line_gets_the_record(self):
        self.history(RECORDED, RECORDED, f"{CAUSE} #2, #1\n{REVERTS} #1,#2")
        rows = json.loads(self.printed("--json"))
        self.assertEqual([row["corrected_by"] for row in rows], [[3], [3], []])
        self.assertEqual([row["reverted_by"] for row in rows], [[3], [3], []])

    def test_a_number_that_is_not_an_earlier_merged_pr_stops_the_run(self):
        for value, named in (("#999", 999), ("#1, #55", 55), ("#3", 3)):
            with self.subTest(value=value):
                self.history(RECORDED, f"{CAUSE} {value}\n{REVERTS} none", RECORDED)
                expected = f"PR #2 names #{named} .*not an earlier merged pull request"
                self.assert_stops(expected)
                self.assert_stops(expected, "--from", "3")

    def test_a_later_unrecorded_pr_shows_in_every_class(self):
        self.history(RECORDED, "", RECORDED, views={"2": VIEWS["11"]})
        rows = table(self.printed())
        self.assertEqual(rows["product docs and data"][5:7], ["0 (1 not recorded)"] * 2)
        self.assertEqual(rows["product code"][5:7], ["0", "0"])

    def test_each_column_counts_its_own_missing_line(self):
        self.history(RECORDED, f"{CAUSE} none")
        self.assertEqual(table(self.printed())["all"][5:7], ["0", "not recorded"])


if __name__ == "__main__":
    unittest.main()
