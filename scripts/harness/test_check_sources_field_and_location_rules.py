import runpy
import sys
import unittest
from pathlib import Path
from typing import Any

from test_check_sources_and_questions import (
    JURISDICTIONS,
    wiring_catalog,
    wiring_evaluation,
    wiring_question,
    wiring_source,
)

SCRIPTS = Path(__file__).resolve().parents[1]
SACRAMENTO = {
    "us-ca-sacramento-county": {"level": "county", "parent": "us-ca"},
    "us-ca-elk-grove": {"level": "city", "name": "Elk Grove", "parent": "us-ca-sacramento-county"},
}


def refusal(**changes):
    refused = {
        "id": "a-question",
        "topic": "housing",
        "expect": "no_source",
        "question_vi": "Câu hỏi",
        "sources": [],
        "must_not_include": ["A guess"],
        "split": "tune",
    }
    return refused | changes


def referral(**changes):
    return refusal(expect="refer", help="legal", sources=["federal-page"]) | changes


class FindErrorsTestCase(unittest.TestCase):
    find_errors: Any

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SCRIPTS))
        try:
            script = runpy.run_path(str(SCRIPTS / "check-sources-and-questions.py"))
        finally:
            sys.path.remove(str(SCRIPTS))
        cls.find_errors = staticmethod(script["find_errors"])

    def assert_source_errors(self, expected, *sources):
        evaluation = wiring_evaluation(wiring_question())
        self.assertEqual(expected, self.find_errors(wiring_catalog(*sources), evaluation))

    def assert_question_errors(self, expected, *questions):
        catalog = wiring_catalog(wiring_source())
        self.assertEqual(expected, self.find_errors(catalog, wiring_evaluation(*questions)))


class SourceRuleTests(FindErrorsTestCase):
    def test_each_bad_source_field_is_named_with_its_source(self):
        for changes, error in (
            ({"access": "sometimes"}, "unknown access"),
            ({"kind": "blog"}, "unknown kind"),
            ({"topics": []}, "bad topics"),
            ({"topics": ["housing", "pets"]}, "bad topics"),
            ({"url": "http://www.ecfr.gov/current"}, "url is not https"),
        ):
            with self.subTest(changes=changes):
                self.assert_source_errors([f"federal-page: {error}"], wiring_source(**changes))

    def test_every_known_access_and_kind_is_accepted(self):
        for changes in (
            {"access": "blocked"},
            {"kind": "guidance"},
            {"kind": "statute"},
            {"kind": "directory"},
        ):
            with self.subTest(changes=changes):
                self.assert_source_errors([], wiring_source(**changes))

    def test_source_in_an_unknown_place_is_named(self):
        elsewhere = wiring_source(id="lost-page", jurisdiction="us-nv", url="https://nv.gov/")
        self.assert_source_errors(["lost-page: unknown jurisdiction"], wiring_source(), elsewhere)

    def test_repeated_source_id_is_named_once(self):
        self.assert_source_errors(
            ["duplicate source id: federal-page"],
            wiring_source(),
            wiring_source(url="https://www.ecfr.gov/other"),
            wiring_source(url="https://www.ecfr.gov/third"),
        )

    def test_two_sources_with_one_url_are_reported_by_url(self):
        self.assert_source_errors(
            [f"duplicate url: {wiring_source()['url']}"],
            wiring_source(),
            wiring_source(id="second-page"),
        )


class QuestionRuleTests(FindErrorsTestCase):
    def test_each_bad_answer_field_is_named_with_its_question(self):
        for changes, error in (
            ({"topic": "pets"}, "unknown topic"),
            ({"origin": "invented"}, "unknown origin"),
            ({"language": "fr"}, "unknown language"),
            ({"help": "financial"}, "unknown help"),
            ({"sources": []}, "sources do not match expect"),
            ({"sources": ["gone-page"]}, "unknown source gone-page"),
            ({"must_include": []}, "answer has no facts"),
        ):
            with self.subTest(changes=changes):
                self.assert_question_errors([f"a-question: {error}"], wiring_question(**changes))

    def test_unknown_expected_result_is_named(self):
        question = refusal(expect="maybe", sources=["federal-page"])
        self.assert_question_errors(["a-question: unknown expect"], question)

    def test_real_vietnamese_question_with_medical_help_is_accepted(self):
        question = wiring_question(origin="real", language="vi", help="medical", split="held-out")
        self.assert_question_errors([], question)

    def test_complete_refusal_and_referral_are_accepted(self):
        self.assert_question_errors([], refusal(), referral(id="second"))

    def test_referral_must_say_which_help(self):
        question = referral()
        del question["help"]
        self.assert_question_errors(["a-question: unknown help"], question)

    def test_refusal_and_referral_need_a_vietnamese_version(self):
        for question in (refusal(), referral()):
            with self.subTest(expect=question["expect"]):
                del question["question_vi"]
                self.assert_question_errors(
                    ["a-question: refusal has no Vietnamese version"], question
                )

    def test_refusal_and_referral_need_limits(self):
        for question in (refusal(must_not_include=[]), referral(must_not_include=[])):
            with self.subTest(expect=question["expect"]):
                self.assert_question_errors(["a-question: refusal has no limits"], question)

    def test_no_source_question_that_lists_a_source_is_named(self):
        question = refusal(sources=["federal-page"])
        self.assert_question_errors(["a-question: sources do not match expect"], question)

    def test_repeated_question_id_is_named(self):
        self.assert_question_errors(
            ["duplicate question id: a-question"], wiring_question(), wiring_question()
        )


class LocationRuleTests(FindErrorsTestCase):
    def errors_for(self, place, **changes):
        catalog = wiring_catalog(wiring_source(jurisdiction=place))
        catalog["jurisdictions"] = JURISDICTIONS | SACRAMENTO
        return self.find_errors(catalog, wiring_evaluation(wiring_question(**changes)))

    def test_rules_of_the_city_and_the_places_around_it_reach_the_user(self):
        for place in JURISDICTIONS:
            with self.subTest(place=place):
                self.assertEqual([], self.errors_for(place))

    def test_city_and_county_rules_never_reach_a_user_elsewhere(self):
        outside = ["a-question: federal-page is outside the user's location"]
        for place in SACRAMENTO:
            with self.subTest(place=place):
                self.assertEqual(outside, self.errors_for(place))
        for place in ("us-ca-santa-clara", "us-ca-san-jose"):
            with self.subTest(place=place):
                profile = {"jurisdiction": "us-ca-elk-grove"}
                self.assertEqual(outside, self.errors_for(place, profile=profile))

    def test_city_rule_does_not_reach_a_user_known_only_by_county(self):
        profile = {"jurisdiction": "us-ca-santa-clara"}
        self.assertEqual(
            ["a-question: federal-page is outside the user's location"],
            self.errors_for("us-ca-san-jose", profile=profile),
        )

    def test_question_that_names_another_city_may_use_its_rules(self):
        named = {"question": "And in Elk Grove?", "also_about": ["us-ca-elk-grove"]}
        self.assertEqual([], self.errors_for("us-ca-elk-grove", **named))

    def test_question_about_an_unknown_place_is_named(self):
        for changes in ({"profile": {"jurisdiction": "us-nv"}}, {"also_about": ["us-nv"]}):
            with self.subTest(changes=changes):
                self.assertEqual(
                    ["a-question: unknown jurisdiction"], self.errors_for("us", **changes)
                )


if __name__ == "__main__":
    unittest.main()
