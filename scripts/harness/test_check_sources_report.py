import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from typing import Any
from unittest import mock

from test_check_sources_and_questions import (
    wiring_catalog,
    wiring_evaluation,
    wiring_question,
    wiring_source,
)

SCRIPTS = Path(__file__).resolve().parents[1]


class December18(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 18)


def load_script() -> Any:
    path = SCRIPTS / "check-sources-and-questions.py"
    spec = importlib.util.spec_from_file_location("check_sources_and_questions", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPTS))
    return module


def page(name, **changes):
    return wiring_source(id=name, url=f"https://example.gov/{name}") | changes


class MainTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.script = load_script()

    def run_main(self, catalog, evaluation, *args, curl=None):
        for name, content in (("sources", catalog), ("eval-questions", evaluation)):
            text = self.script.yaml.safe_dump(content, allow_unicode=True)
            (self.data / f"{name}.yaml").write_text(text, encoding="utf-8")
        refused = mock.Mock(side_effect=AssertionError("curl started without --urls"))
        output, code = io.StringIO(), None
        with (
            mock.patch.object(self.script, "DATA", self.data),
            mock.patch.object(self.script, "date", December18),
            mock.patch.object(self.script.subprocess, "run", curl or refused),
            mock.patch.object(sys, "argv", ["check-sources-and-questions.py", *args]),
            redirect_stdout(output),
        ):
            try:
                self.script.main()
            except SystemExit as stop:
                code = stop.code
        return code, output.getvalue()


class ReportTests(MainTestCase):
    def test_valid_data_ends_normally_with_the_counts(self):
        catalog = wiring_catalog(page("federal-page"), page("refusing-page", access="blocked"))
        evaluation = wiring_evaluation(
            wiring_question(question_vi="Câu hỏi"),
            wiring_question(id="second", origin="real", language="vi", split="held-out"),
            wiring_question(id="third", sources=["refusing-page"], question="How soon?"),
        )
        code, output = self.run_main(catalog, evaluation)
        self.assertIsNone(code)
        lines = output.splitlines()
        self.assertIn("2 sources {'auto': 1, 'blocked': 1}", lines)
        self.assertIn("3 questions {'answer': 3}", lines)
        self.assertIn("2 asked in Vietnamese, 1 from real people", lines)
        self.assertIn("by topic {'housing': 3}", lines)
        self.assertIn("unused sources: none", lines)
        self.assertIn("due for recheck today: none", lines)

    def test_questions_are_counted_by_set_split_and_city(self):
        evaluation = wiring_evaluation(
            wiring_question(),
            wiring_question(id="second", set="boundary", split="held-out"),
            wiring_question(
                id="third",
                set="safety",
                must_not_include=["A guess"],
                profile={"jurisdiction": "us-ca-santa-clara"},
            ),
        )
        code, output = self.run_main(wiring_catalog(page("federal-page")), evaluation)
        self.assertIsNone(code)
        lines = output.splitlines()
        self.assertIn("by set {'core': 1, 'boundary': 1, 'safety': 1}", lines)
        self.assertIn("by split {'tune': 2, 'held-out': 1}", lines)
        self.assertIn("by city {'us-ca-san-jose': 2, 'us-ca-santa-clara': 1}", lines)

    def test_bad_data_stops_with_every_error_and_no_counts(self):
        catalog = wiring_catalog(page("federal-page", kind="blog"))
        evaluation = wiring_evaluation(wiring_question(must_include=[]))
        code, output = self.run_main(catalog, evaluation)
        self.assertEqual("federal-page: unknown kind\na-question: answer has no facts", code)
        self.assertEqual("", output)

    def test_official_source_no_question_uses_is_listed(self):
        catalog = wiring_catalog(page("federal-page"), page("spare-page"))
        code, output = self.run_main(catalog, wiring_evaluation(wiring_question()))
        self.assertIsNone(code)
        self.assertIn("unused sources: ['spare-page']", output.splitlines())

    def test_only_facts_from_unread_blocked_pages_are_listed_for_reading(self):
        catalog = wiring_catalog(
            page("federal-page"),
            page("unread-page", access="blocked"),
            page("archived-page", access="blocked", archive_copy=date(2026, 12, 1)),
        )
        evaluation = wiring_evaluation(
            wiring_question(question="Open?"),
            wiring_question(id="archived", question="Saved?", sources=["archived-page"]),
            wiring_question(
                id="unread",
                question="How soon?",
                sources=["federal-page", "unread-page"],
                must_include=["Within 10 days", "By mail"],
            ),
        )
        code, output = self.run_main(catalog, evaluation)
        self.assertIsNone(code)
        start = output.index("facts nobody has read")
        self.assertEqual(
            "facts nobody has read on the page or an archive copy (1):\n\n"
            "unread: How soon?\n  [ ] Within 10 days\n  [ ] By mail\n"
            "  https://example.gov/unread-page\n\n",
            output[start : output.index("due for recheck")],
        )

    def test_recheck_is_due_from_its_day_on_and_not_before(self):
        days = {"past": 17, "today": 18, "tomorrow": 19}
        sources = [page(f"{n}-page", recheck_on=date(2026, 12, d)) for n, d in days.items()]
        questions = [
            wiring_question(id=f"{n}-fact", sources=[f"{n}-page"], changes_on=date(2026, 12, d))
            for n, d in days.items()
        ]
        _, output = self.run_main(wiring_catalog(*sources), wiring_evaluation(*questions))
        due = ["past-page", "today-page", "past-fact", "today-fact"]
        self.assertIn(f"due for recheck today: {due}", output.splitlines())


if __name__ == "__main__":
    unittest.main()
