import io
import os
import runpy
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, date, datetime
from pathlib import Path
from unittest import TestCase

MOD_PATH = Path(__file__).resolve().with_name("refresh-due-state.py")


def load_mod():
    return runpy.run_path(str(MOD_PATH))


def fixed_now(year, month, day, hour=2, minute=0, second=0):
    return lambda: datetime(year, month, day, hour, minute, second, tzinfo=UTC)


class RefreshDueStateTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / "last-publish-date"

    def test_due_check_refuses_one_day_after_publish(self):
        mod = load_mod()
        self.state.write_text("2026-12-26\n", encoding="utf-8")
        now = fixed_now(2026, 12, 27)
        self.assertEqual(
            mod["is_publish_due"](self.state, now=now),
            (False, date(2026, 12, 27), date(2026, 12, 26)),
        )
        out = io.StringIO()
        with redirect_stdout(out):
            code = mod["main"](["--state-file", str(self.state)], now=now)
        self.assertEqual(code, 1)
        self.assertIn("not due: last=2026-12-26 today=2026-12-27", out.getvalue())

    def test_due_check_publishes_three_days_after_publish(self):
        mod = load_mod()
        self.state.write_text("2026-12-26\n", encoding="utf-8")
        for day_num, expected in ((26, False), (28, False), (29, True), (30, True)):
            due, _, _ = mod["is_publish_due"](self.state, now=fixed_now(2026, 12, day_num))
            self.assertEqual(due, expected)
        out = io.StringIO()
        with redirect_stdout(out):
            code = mod["main"](["--state-file", str(self.state)], now=fixed_now(2026, 12, 29))
        self.assertEqual(code, 0)
        self.assertIn("due: last=2026-12-26 today=2026-12-29", out.getvalue())

    def test_due_date_uses_vietnam_calendar_day(self):
        mod = load_mod()
        self.state.write_text("2026-12-26\n", encoding="utf-8")
        self.assertEqual(
            mod["is_publish_due"](self.state, now=fixed_now(2026, 12, 28, 16, 59, 59)),
            (False, date(2026, 12, 28), date(2026, 12, 26)),
        )
        self.assertEqual(
            mod["is_publish_due"](self.state, now=fixed_now(2026, 12, 28, 17, 0, 0)),
            (True, date(2026, 12, 29), date(2026, 12, 26)),
        )

    def test_missing_state_file_counts_as_due(self):
        mod = load_mod()
        self.assertEqual(mod["DEFAULT_STATE_PATH"], Path("/var/lib/feliroo/last-publish-date"))
        out = io.StringIO()
        with redirect_stdout(out):
            code = mod["main"]([], state_path=self.state, now=fixed_now(2026, 12, 29))
        self.assertEqual(code, 0)
        self.assertIn("due: last=none today=2026-12-29", out.getvalue())

    def test_record_publish_date_and_default_now(self):
        mod = load_mod()
        nested = self.root / "nested" / "last-publish-date"
        out = io.StringIO()
        with redirect_stdout(out):
            code = mod["main"](
                ["--state-file", str(nested), "--record"], now=fixed_now(2026, 12, 28, 18)
            )
        self.assertEqual(code, 0)
        self.assertEqual(nested.read_text(encoding="utf-8"), "2026-12-29\n")
        self.assertIn("recorded: 2026-12-29", out.getvalue())
        due, today, last = mod["is_publish_due"](self.state)
        self.assertEqual((due, last, isinstance(today, date)), (True, None, True))

    def test_invalid_symlink_or_unreadable_state_exits_2(self):
        mod = load_mod()
        target, link, bad = self.root / "real", self.root / "link", self.root / "bad"
        target.write_text("2026-12-26\n", encoding="utf-8")
        os.symlink(target, link)
        bad.write_text("20261226", encoding="utf-8")
        directory = self.root / "dir"
        directory.mkdir()
        for argv in (
            ["--state-file", str(link)],
            ["--state-file", str(bad)],
            ["--state-file", str(directory)],
            ["--state-file", str(link), "--record"],
        ):
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(mod["main"](argv), 2)
            self.assertIn("error:", err.getvalue())
