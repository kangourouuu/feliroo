from contextlib import redirect_stderr
from io import StringIO

from test_snapshot_issues import FakeGh, SyncCase, issue, row, source

PASSED_ON = "2026-12-27"
PASSED = f"Snapshot fetch passed on {PASSED_ON}; closing this issue."
NOT_OFFICIAL = "This source is no longer an official fetched source."


def close(number, comment):
    return ["issue", "close", str(number), "--comment", comment]


class PassingAndRemovedSourceTests(SyncCase):
    def test_passing_rows_close_open_issue_and_name_run_date(self):
        for result in ("saved", "unchanged"):
            fake = FakeGh([issue(4, "a")])
            rows = {"a": row(result, last_checked=PASSED_ON)}
            self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0, result)
            self.assertEqual(fake.writes, [close(4, PASSED)], result)
            self.assertEqual(fake.find(4)["state"], "CLOSED", result)

    def test_passing_source_without_open_issue_writes_nothing(self):
        fake = FakeGh()
        rows = {"a": row("saved", last_checked=PASSED_ON)}
        self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0)
        self.assertEqual(fake.writes, [])
        self.assertEqual(fake.issues, [])

    def test_closed_older_issue_stays_closed_for_passing_source(self):
        fake = FakeGh([issue(3, "a", state="CLOSED")])
        rows = {"a": row("unchanged", last_checked=PASSED_ON)}
        self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0)
        self.assertEqual((fake.writes, fake.find(3)["state"]), ([], "CLOSED"))

    def test_skipped_row_and_manual_source_leave_open_issue_unchanged(self):
        cases = {
            "skipped row": ({"a": row("skipped")}, [source("a")]),
            "manual source with failing row": ({"a": row("kept")}, [source("a", refresh="manual")]),
            "manual source with passing row": (
                {"a": row("saved")},
                [source("a", refresh="manual")],
            ),
        }
        for name, (rows, sources) in cases.items():
            fake = FakeGh([issue(4, "a", body="keep me")])
            self.assertEqual(self.sync(fake, rows=rows, sources=sources), 0, name)
            self.assertEqual(fake.writes, [], name)
            self.assertEqual(
                (fake.find(4)["state"], fake.find(4)["body"]), ("OPEN", "keep me"), name
            )

    def test_non_official_source_closes_open_issue_with_note_even_without_row(self):
        cases = {
            "failing row": ({"a": row("kept")}, [source("a", official=False)]),
            "passing row": ({"a": row("saved")}, [source("a", official=False)]),
            "no status row": ({}, [source("a", official=False)]),
        }
        for name, (rows, sources) in cases.items():
            fake = FakeGh([issue(4, "a")])
            self.assertEqual(self.sync(fake, rows=rows, sources=sources), 0, name)
            self.assertEqual(fake.writes, [close(4, NOT_OFFICIAL)], name)
            self.assertEqual(fake.find(4)["state"], "CLOSED", name)

    def test_removed_id_closes_open_issue_with_note(self):
        cases = {"row present": {"a": row("kept")}, "no status row": {}}
        for name, rows in cases.items():
            fake = FakeGh([issue(4, "a")])
            self.assertEqual(self.sync(fake, rows=rows, sources=[]), 0, name)
            self.assertEqual(fake.writes, [close(4, NOT_OFFICIAL)], name)

    def test_non_official_or_removed_source_without_open_issue_creates_nothing(self):
        cases = {
            "non-official": ({"a": row("kept")}, [source("a", official=False)]),
            "removed": ({"a": row("kept")}, []),
        }
        for name, (rows, sources) in cases.items():
            fake = FakeGh([issue(3, "a", state="CLOSED")])
            self.assertEqual(self.sync(fake, rows=rows, sources=sources), 0, name)
            self.assertEqual((fake.writes, fake.find(3)["state"]), ([], "CLOSED"), name)

    def test_passing_source_closes_every_open_issue_and_keeps_closed_one(self):
        fake = FakeGh([issue(2, "a"), issue(5, "a"), issue(8, "a", state="CLOSED")])
        rows = {"a": row("saved", last_checked=PASSED_ON)}
        self.assertEqual(self.sync(fake, rows=rows, sources=[source("a")]), 0)
        self.assertEqual(fake.writes, [close(2, PASSED), close(5, PASSED)])
        self.assertEqual([fake.find(n)["state"] for n in (2, 5, 8)], ["CLOSED", "CLOSED", "CLOSED"])

    def test_failed_close_exits_1_and_stops_later_closes(self):
        fake = FakeGh([issue(2, "a"), issue(5, "a")], fail_write_at=1)
        rows = {"a": row("saved", last_checked=PASSED_ON)}
        with redirect_stderr(StringIO()) as stderr:
            code = self.sync(fake, rows=rows, sources=[source("a")])
        self.assertEqual((code, len(fake.writes)), (1, 1))
        self.assertIn("0 write(s) already landed", stderr.getvalue())
        self.assertEqual([fake.find(n)["state"] for n in (2, 5)], ["OPEN", "OPEN"])
