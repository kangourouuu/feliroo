import unittest
from pathlib import Path

import yaml
from test_check_sources_and_questions import wiring_catalog, wiring_evaluation, wiring_question
from test_check_sources_field_and_location_rules import FindErrorsTestCase
from test_check_sources_report import MainTestCase, page

DATA = Path(__file__).resolve().parents[2] / "data"
ENGLISH = "I pay $2,000 in a 20-unit building. How much can it go up?"
VIETNAMESE = "Tôi trả 2.000 đô trong chung cư 20 căn. Được tăng bao nhiêu?"


def variant(**changes):
    worded = {"text": "rent $2,000, 20 units, max?", "language": "en", "kind": "short"}
    return worded | changes


def parent(*variants, **changes):
    question = wiring_question(question=ENGLISH, question_vi=VIETNAMESE, variants=list(variants))
    return question | changes


class VariantTestCase(FindErrorsTestCase):
    def assert_variant_errors(self, expected, *variants):
        named = [f"a-question: variant {problem}" for problem in expected]
        self.assert_question_errors(named, parent(*variants))


class VariantFieldTests(VariantTestCase):
    def test_every_known_kind_and_language_is_accepted(self):
        for kind in ("short", "typo", "mixed", "indirect"):
            for language in ("en", "vi"):
                with self.subTest(kind=kind, language=language):
                    self.assert_variant_errors([], variant(kind=kind, language=language))

    def test_unknown_kind_is_named(self):
        self.assert_variant_errors(["1: unknown kind"], variant(kind="slang"))

    def test_unknown_language_is_named(self):
        self.assert_variant_errors(["1: unknown language"], variant(language="es"))

    def test_missing_or_blank_field_is_named(self):
        for field in ("text", "language", "kind"):
            absent = variant()
            del absent[field]
            for broken in (absent, variant(**{field: " "}), variant(**{field: None})):
                with self.subTest(field=field, variant=broken):
                    self.assert_variant_errors([f"1: missing field {field}"], broken)

    def test_unknown_field_is_named(self):
        for field in ("split", "must_include"):
            with self.subTest(field=field):
                self.assert_variant_errors(
                    [f"1: unknown field {field}"], variant(**{field: "tune"})
                )

    def test_the_broken_variant_is_counted_from_one(self):
        self.assert_variant_errors(["2: unknown kind"], variant(), variant(kind="slang"))

    def test_entry_that_is_not_a_mapping_is_named(self):
        self.assert_variant_errors(["1: is not a mapping"], "rent $2,000, 20 units")

    def test_variants_that_are_not_a_list_are_named(self):
        for value in (None, "a text", variant()):
            with self.subTest(variants=value):
                self.assert_question_errors(
                    ["a-question: variants is not a list"], parent(variants=value)
                )


class VariantTextTests(VariantTestCase):
    def test_parent_text_in_other_case_and_spacing_is_refused(self):
        for language, text in (("en", ENGLISH), ("vi", VIETNAMESE)):
            with self.subTest(language=language):
                copied = variant(text=f"  {text.upper().replace(' ', '   ')} ", language=language)
                self.assert_variant_errors(["1: same as the parent text"], copied)

    def test_dropped_added_or_changed_number_is_refused(self):
        texts = (
            "rent $2,000, max?",
            "rent $2,000, 20 units, 1 bed, max?",
            "rent $2,100, 20 units, max?",
            "rent $2.5, 20 units, max?",
        )
        for text in texts:
            with self.subTest(text=text):
                self.assert_variant_errors(
                    ["1: numbers differ from the parent"], variant(text=text)
                )

    def test_thousands_separator_does_not_change_a_number(self):
        for text in ("$2000, 20 units, max?", "2.000 đô, 20 căn, tối đa?"):
            with self.subTest(text=text):
                self.assert_variant_errors([], variant(text=text))

    def test_vietnamese_variant_is_compared_with_the_vietnamese_parent(self):
        question = wiring_question(
            question="What can I pay from March?", question_vi="Từ tháng 3 tôi trả bao nhiêu?"
        )
        with_month = variant(text="Tháng 3 trả sao?", language="vi")
        self.assert_question_errors([], question | {"variants": [with_month]})
        without_month = variant(text="Trả sao?", language="vi")
        self.assert_question_errors(
            ["a-question: variant 1: numbers differ from the parent"],
            question | {"variants": [without_month]},
        )

    def test_vietnamese_variant_without_a_vietnamese_parent_uses_the_english_one(self):
        question = wiring_question(question="Can I pay $50?")
        kept = variant(text="Trả $50 được không?", language="vi")
        self.assert_question_errors([], question | {"variants": [kept]})
        dropped = variant(text="Trả được không?", language="vi")
        self.assert_question_errors(
            ["a-question: variant 1: numbers differ from the parent"],
            question | {"variants": [dropped]},
        )


class VariantReportTests(MainTestCase):
    def test_variants_are_counted_by_kind(self):
        evaluation = wiring_evaluation(
            parent(variant(), variant(kind="typo")),
            parent(variant(), id="second"),
            wiring_question(id="third"),
        )
        code, output = self.run_main(wiring_catalog(page("federal-page")), evaluation)
        self.assertIsNone(code)
        self.assertIn("variants by kind {'short': 2, 'typo': 1}", output.splitlines())


class CommittedVariantTests(FindErrorsTestCase):
    def test_the_committed_variants_pass_and_copy_no_real_question(self):
        catalog = yaml.safe_load((DATA / "sources.yaml").read_text(encoding="utf-8"))
        evaluation = yaml.safe_load((DATA / "eval-questions.yaml").read_text(encoding="utf-8"))
        self.assertEqual([], self.find_errors(catalog, evaluation))
        parents = [q for q in evaluation["questions"] if q.get("variants")]
        self.assertTrue(parents)
        self.assertNotIn("real", [q.get("origin") for q in parents])


if __name__ == "__main__":
    unittest.main()
