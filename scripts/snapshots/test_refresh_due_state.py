import io
import os
import runpy
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, date, datetime
from pathlib import Path
from unittest import TestCase

MOD_PATH = Path(__file__).resolve().with_name("refresh-due-state.py")


def fixed_now(year, month, day, hour=2, minute=0, second=0):
    return lambda: datetime(year, month, day, hour, minute, second, tzinfo=UTC)


class RefreshDueStateTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / "last-publish-date"
        self.mod = runpy.run_path(str(MOD_PATH))

    def assert_cli(self, argv, expected_code, expected_text, is_err=False, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = self.mod["main"](argv, **kwargs)
        self.assertEqual(code, expected_code)
        self.assertIn(expected_text, err.getvalue() if is_err else out.getvalue())

    def test_due_check_refuses_one_day_after_publish(self):
        self.state.write_text("2026-12-26\n", encoding="utf-8")
        now = fixed_now(2026, 12, 27)
        self.assertEqual(
            self.mod["is_publish_due"](self.state, now=now),
            (False, date(2026, 12, 27), date(2026, 12, 26)),
        )
        self.assert_cli(
            ["--state-file", str(self.state)],
            1,
            "not due: last=2026-12-26 today=2026-12-27",
            now=now,
        )

    def test_due_check_publishes_three_days_after_publish(self):
        self.state.write_text("2026-12-26\n", encoding="utf-8")
        for day_num, expected in ((26, False), (28, False), (29, True), (30, True)):
            self.assertEqual(
                self.mod["is_publish_due"](self.state, now=fixed_now(2026, 12, day_num))[0],
                expected,
            )
        self.assert_cli(
            ["--state-file", str(self.state)],
            0,
            "due: last=2026-12-26 today=2026-12-29",
            now=fixed_now(2026, 12, 29),
        )

    def test_due_date_uses_vietnam_calendar_day(self):
        self.state.write_text("2026-12-26\n", encoding="utf-8")
        self.assertEqual(
            self.mod["is_publish_due"](self.state, now=fixed_now(2026, 12, 28, 16, 59, 59)),
            (False, date(2026, 12, 28), date(2026, 12, 26)),
        )
        self.assertEqual(
            self.mod["is_publish_due"](self.state, now=fixed_now(2026, 12, 28, 17, 0, 0)),
            (True, date(2026, 12, 29), date(2026, 12, 26)),
        )

    def test_missing_state_file_counts_as_due(self):
        self.assertEqual(self.mod["DEFAULT_STATE_PATH"], Path("/var/lib/feliroo/last-publish-date"))
        self.assert_cli(
            [],
            0,
            "due: last=none today=2026-12-29",
            state_path=self.state,
            now=fixed_now(2026, 12, 29),
        )

    def test_record_publish_date_and_default_now(self):
        nested = self.root / "nested" / "last-publish-date"
        self.assert_cli(
            ["--state-file", str(nested), "--record"],
            0,
            "recorded: 2026-12-29",
            now=fixed_now(2026, 12, 28, 18),
        )
        self.assertEqual(nested.read_text(encoding="utf-8"), "2026-12-29\n")
        due, today, last = self.mod["is_publish_due"](self.state)
        self.assertEqual((due, last, isinstance(today, date)), (True, None, True))

    def test_invalid_symlink_or_unreadable_state_exits_2(self):
        target, link, bad = self.root / "real", self.root / "link", self.root / "bad"
        target.write_text("2026-12-26\n", encoding="utf-8")
        os.symlink(target, link)
        bad.write_text("20261226", encoding="utf-8")
        (self.root / "dir").mkdir()
        for argv in (
            ["--state-file", str(link)],
            ["--state-file", str(bad)],
            ["--state-file", str(self.root / "dir")],
            ["--state-file", str(link), "--record"],
        ):
            self.assert_cli(argv, 2, "error:", is_err=True)
