import unittest

from test_check_conversations import read_data
from test_check_sources_and_questions import wiring_evaluation, wiring_question
from test_check_sources_field_and_location_rules import FindErrorsTestCase

ELK_GROVE = {"jurisdiction": "us-ca-elk-grove"}
NAMED_BUT_NOT_LISTED = "a-question: text names Elk Grove, but also_about does not list it"
LISTED_BUT_NOT_NAMED = "a-question: text does not name Elk Grove"


def variant(text, language="en"):
    return {"text": text, "language": language, "kind": "short"}


class QuestionPlaceTestCase(FindErrorsTestCase):
    def assert_errors(self, expected, **changes):
        question = wiring_question(topic="taxes-and-work", sources=["dir-minimum-wage"]) | changes
        errors = self.find_errors(read_data("sources"), wiring_evaluation(question))
        self.assertEqual(expected, errors)


class CityThatIsNotListedTests(QuestionPlaceTestCase):
    def test_city_named_in_the_question_must_be_listed(self):
        text = "What is the minimum wage in Elk Grove?"
        self.assert_errors([NAMED_BUT_NOT_LISTED], question=text)
        self.assert_errors([], question=text, also_about=["us-ca-elk-grove"])

    def test_city_named_only_in_the_vietnamese_question_must_be_listed(self):
        self.assert_errors(
            [NAMED_BUT_NOT_LISTED],
            question="What is the minimum wage there?",
            question_vi="Lương tối thiểu ở Elk Grove là bao nhiêu?",
        )

    def test_city_named_only_in_one_variant_must_be_listed(self):
        self.assert_errors(
            [NAMED_BUT_NOT_LISTED],
            question="What is the minimum wage?",
            variants=[variant("min wage?"), variant("lương ở Elk Grove?", "vi")],
        )

    def test_every_city_that_is_missing_is_reported(self):
        self.assert_errors(
            [
                "a-question: text names Sacramento, but also_about does not list it",
                NAMED_BUT_NOT_LISTED,
            ],
            question="Compare the minimum wage in San Jose, Sacramento and Elk Grove.",
        )

    def test_own_city_of_the_user_is_not_listed(self):
        self.assert_errors([], question="What is the minimum wage in San Jose?")
        self.assert_errors([], question="What is the minimum wage in Elk Grove?", profile=ELK_GROVE)

    def test_county_or_another_place_with_a_longer_name_is_not_listed(self):
        for text in ("And in Sacramento County?", "And in West Sacramento?"):
            with self.subTest(text=text):
                self.assert_errors([], question=text)


class ListedPlaceTests(QuestionPlaceTestCase):
    def test_wage_page_of_a_city_that_the_question_does_not_name_is_refused(self):
        self.assert_errors(
            ["a-question: text does not name San José"],
            question="What is the minimum wage in Elk Grove?",
            profile=ELK_GROVE,
            also_about=["us-ca-san-jose"],
            sources=["sj-minimum-wage"],
        )

    def test_every_text_must_name_a_listed_city(self):
        named = {
            "question": "What is the minimum wage in Elk Grove?",
            "question_vi": "Lương tối thiểu ở Elk Grove là bao nhiêu?",
            "variants": [variant("min wage Elk Grove?"), variant("lương Elk Grove?", "vi")],
            "also_about": ["us-ca-elk-grove"],
        }
        self.assert_errors([], **named)
        for changes in (
            {"question": "What is the minimum wage there?"},
            {"question_vi": "Lương tối thiểu ở đó là bao nhiêu?"},
            {"variants": [variant("min wage Elk Grove?"), variant("lương ở đó?", "vi")]},
        ):
            with self.subTest(changes=changes):
                self.assert_errors([LISTED_BUT_NOT_NAMED], **named | changes)

    def test_question_without_a_text_names_no_city(self):
        self.assert_errors([LISTED_BUT_NOT_NAMED], also_about=["us-ca-elk-grove"])

    def test_county_may_not_be_listed(self):
        self.assert_errors(
            ["a-question: also_about Sacramento County is not a city"],
            question="What is the minimum wage in Sacramento County?",
            also_about=["us-ca-sacramento-county"],
        )

    def test_broken_variant_is_reported_once(self):
        self.assert_errors(
            ["a-question: variant 1: is not a mapping"],
            question="What is the minimum wage in Elk Grove?",
            variants=["min wage?"],
            also_about=["us-ca-elk-grove"],
        )


if __name__ == "__main__":
    unittest.main()
