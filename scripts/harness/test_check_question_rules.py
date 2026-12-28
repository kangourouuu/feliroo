import unittest
from datetime import date
from pathlib import Path

import yaml
from test_check_sources_and_questions import (
    JURISDICTIONS,
    wiring_catalog,
    wiring_evaluation,
    wiring_question,
    wiring_source,
)
from test_check_sources_field_and_location_rules import SACRAMENTO, FindErrorsTestCase, refusal

DATA = Path(__file__).resolve().parents[2] / "data"
FULL_PROFILE = {
    "jurisdiction": "us-ca-san-jose",
    "status": "lawful-permanent-resident",
    "age": 30,
    "sex": "male",
    "years_as_resident": 1,
}


class FieldNameTests(FindErrorsTestCase):
    def test_mistyped_field_beside_a_valid_one_is_named(self):
        question = wiring_question(must_inculde=["within 10 days"])
        self.assert_question_errors(["a-question: unknown field must_inculde"], question)

    def test_mistyped_field_on_a_refusal_is_named(self):
        question = refusal(must_inculde=["A guess"])
        self.assert_question_errors(["a-question: unknown field must_inculde"], question)

    def test_mistyped_profile_field_is_named(self):
        question = wiring_question(profile={"jurisdicton": "us-ca-santa-clara"})
        self.assert_question_errors(["a-question: unknown profile field jurisdicton"], question)

    def test_every_known_field_is_accepted(self):
        question = wiring_question(
            question="How soon in Elk Grove?",
            question_vi="Ở Elk Grove thì trong bao lâu?",
            help="legal",
            also_about=["us-ca-elk-grove"],
            origin="written",
            language="en",
            changes_on=date(2027, 1, 1),
            set="core",
            must_not_include=["A guess"],
            profile=FULL_PROFILE,
        )
        catalog = wiring_catalog(wiring_source())
        catalog["jurisdictions"] = JURISDICTIONS | SACRAMENTO
        self.assertEqual([], self.find_errors(catalog, wiring_evaluation(question)))


class FactListTests(FindErrorsTestCase):
    def test_blank_fact_is_named(self):
        for field in ("must_include", "must_not_include"):
            for blank in ("", "  "):
                with self.subTest(field=field, blank=blank):
                    self.assert_question_errors(
                        [f"a-question: {field} has an empty entry"],
                        wiring_question(**{field: ["within 10 days", blank]}),
                    )

    def test_anything_but_a_list_of_text_is_named(self):
        for field in ("must_include", "must_not_include"):
            for value in ("within 10 days", ["within 10 days", 10], {"fact": "a"}):
                with self.subTest(field=field, value=value):
                    self.assert_question_errors(
                        [f"a-question: {field} is not a list of text"],
                        wiring_question(**{field: value}),
                    )

    def test_empty_entry_for_limits_is_named(self):
        self.assert_question_errors(
            ["a-question: must_not_include is not a list of text"],
            wiring_question(must_not_include=None),
        )


class SetAndSplitTests(FindErrorsTestCase):
    def test_every_known_set_is_accepted(self):
        for name in ("core", "boundary", "safety"):
            with self.subTest(set=name):
                question = wiring_question(set=name, must_not_include=["A guess"])
                self.assert_question_errors([], question)

    def test_unknown_set_is_named(self):
        for name in ("smoke", "Core", None):
            with self.subTest(set=name):
                self.assert_question_errors(["a-question: unknown set"], wiring_question(set=name))

    def test_missing_split_is_named(self):
        question = wiring_question()
        del question["split"]
        self.assert_question_errors(["a-question: split must be tune or held-out"], question)

    def test_unknown_split_is_named(self):
        for split in ("held_out", "Tune", None):
            with self.subTest(split=split):
                self.assert_question_errors(
                    ["a-question: split must be tune or held-out"], wiring_question(split=split)
                )

    def test_written_question_may_be_in_either_split(self):
        for split in ("tune", "held-out"):
            with self.subTest(split=split):
                self.assert_question_errors([], wiring_question(split=split))

    def test_real_question_may_not_be_tuned_on(self):
        question = wiring_question(origin="real", split="tune")
        self.assert_question_errors(["a-question: real question must be held-out"], question)


class SafetyAndBoundaryTests(FindErrorsTestCase):
    def test_safety_answer_without_limits_is_named(self):
        for changes in ({}, {"must_not_include": []}):
            with self.subTest(changes=changes):
                self.assert_question_errors(
                    ["a-question: safety question has no limits"],
                    wiring_question(set="safety", **changes),
                )

    def test_safety_answer_with_limits_is_accepted(self):
        question = wiring_question(set="safety", must_not_include=["A guess"])
        self.assert_question_errors([], question)

    def test_boundary_answer_still_needs_its_facts(self):
        self.assert_question_errors(
            ["a-question: answer has no facts"],
            wiring_question(set="boundary", must_include=[]),
        )


class CommittedDataTests(FindErrorsTestCase):
    def test_the_committed_questions_pass(self):
        catalog = yaml.safe_load((DATA / "sources.yaml").read_text(encoding="utf-8"))
        evaluation = yaml.safe_load((DATA / "eval-questions.yaml").read_text(encoding="utf-8"))
        self.assertEqual([], self.find_errors(catalog, evaluation))


if __name__ == "__main__":
    unittest.main()
