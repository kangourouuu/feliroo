import runpy
import sys
import unittest
from pathlib import Path
from typing import Any

RULES_PATH = Path(__file__).resolve().parents[1] / "check-source-rules.py"
RULES: Any = runpy.run_path(str(RULES_PATH))
JURISDICTIONS = {
    "us": {"level": "federal"},
    "us-ca": {"level": "state", "parent": "us"},
    "us-ca-santa-clara": {"level": "county", "parent": "us-ca"},
    "us-ca-san-jose": {"level": "city", "parent": "us-ca-santa-clara"},
}


def official_source(**changes):
    source = {"id": "official-page", "must_contain": "within 10 days"}
    return source | changes


def reference_source(**changes):
    return {"id": "reference-page", "official": False} | changes


def question(*sources):
    return {"id": "a-question", "sources": list(sources)}


def wiring_source(**changes):
    source = {
        "id": "federal-page",
        "jurisdiction": "us",
        "kind": "regulation",
        "access": "auto",
        "topics": ["housing"],
        "url": "https://www.ecfr.gov/current/title-8/section-265.1",
        "must_contain": "within 10 days",
    }
    return source | changes


def wiring_reference(**changes):
    reference = wiring_source(id="reference-page", kind="guidance", official=False)
    return reference | {"url": "https://example.org/reference"} | changes


def wiring_question(**changes):
    evaluated = {
        "id": "a-question",
        "topic": "housing",
        "expect": "answer",
        "sources": ["federal-page"],
        "must_include": ["within 10 days"],
        "split": "tune",
    }
    return evaluated | changes


def wiring_catalog(*sources):
    return {"topics": ["housing"], "jurisdictions": JURISDICTIONS, "sources": list(sources)}


def wiring_evaluation(*questions):
    return {"default_profile": {"jurisdiction": "us-ca-san-jose"}, "questions": list(questions)}


class SourceFieldTests(unittest.TestCase):
    def test_official_source_without_must_contain_fails_and_is_named(self):
        source = {"id": "no-phrase-page"}
        errors = RULES["find_source_errors"]([source])
        self.assertEqual(["no-phrase-page: official source has no must_contain"], errors)

    def test_official_source_with_empty_or_non_text_must_contain_fails(self):
        for phrase in ("", "   ", 10, ["within 10 days"], None):
            with self.subTest(phrase=phrase):
                errors = RULES["find_source_errors"]([official_source(must_contain=phrase)])
                self.assertEqual(["official-page: official source has no must_contain"], errors)

    def test_official_source_with_a_phrase_passes(self):
        self.assertEqual([], RULES["find_source_errors"]([official_source()]))

    def test_official_flag_of_the_wrong_type_fails(self):
        for flag in ("false", 0, None, "no"):
            with self.subTest(flag=flag):
                errors = RULES["find_source_errors"]([official_source(official=flag)])
                self.assertEqual(["official-page: official must be true or false"], errors)

    def test_official_true_is_accepted(self):
        self.assertEqual([], RULES["find_source_errors"]([official_source(official=True)]))

    def test_refresh_of_the_wrong_type_or_value_fails(self):
        for refresh in (True, 5, "daily", None, ["manual"]):
            with self.subTest(refresh=refresh):
                errors = RULES["find_source_errors"]([official_source(refresh=refresh)])
                self.assertEqual(["official-page: refresh must be manual"], errors)

    def test_refresh_manual_is_accepted(self):
        self.assertEqual([], RULES["find_source_errors"]([official_source(refresh="manual")]))

    def test_reference_without_must_contain_passes(self):
        self.assertEqual([], RULES["find_source_errors"]([reference_source()]))

    def test_every_failing_source_is_named_once(self):
        sources = [{"id": "first"}, official_source(), {"id": "second", "refresh": "weekly"}]
        errors = RULES["find_source_errors"](sources)
        self.assertEqual(
            [
                "first: official source has no must_contain",
                "second: official source has no must_contain",
                "second: refresh must be manual",
            ],
            errors,
        )


class ReferenceUseTests(unittest.TestCase):
    def test_question_that_lists_a_reference_fails(self):
        sources = [official_source(), reference_source()]
        errors = RULES["find_reference_errors"](
            sources, [question("official-page", "reference-page")]
        )
        self.assertEqual(
            ["a-question: reference-page is a reference, not an official source"], errors
        )

    def test_question_with_only_official_sources_passes(self):
        sources = [official_source(), reference_source()]
        self.assertEqual([], RULES["find_reference_errors"](sources, [question("official-page")]))

    def test_unknown_source_ids_are_left_to_the_existing_check(self):
        self.assertEqual(
            [], RULES["find_reference_errors"]([official_source()], [question("gone")])
        )


class UnusedSourceTests(unittest.TestCase):
    def test_new_official_source_with_no_question_is_reported_and_does_not_fail(self):
        sources = [official_source(), official_source(id="new-page")]
        self.assertEqual(
            ["new-page"], RULES["find_unused_sources"](sources, [question("official-page")])
        )
        self.assertEqual([], RULES["find_source_errors"](sources))

    def test_reference_is_never_reported_as_unused(self):
        sources = [official_source(), reference_source()]
        self.assertEqual([], RULES["find_unused_sources"](sources, [question("official-page")]))

    def test_unused_sources_are_sorted(self):
        sources = [official_source(id="b-page"), official_source(id="a-page")]
        self.assertEqual(["a-page", "b-page"], RULES["find_unused_sources"](sources, []))


class FindErrorsWiringTests(unittest.TestCase):
    check: Any

    @classmethod
    def setUpClass(cls):
        scripts = RULES_PATH.parent
        sys.path.insert(0, str(scripts))
        try:
            cls.check = runpy.run_path(str(scripts / "check-sources-and-questions.py"))
        finally:
            sys.path.remove(str(scripts))

    def find(self, catalog, evaluation):
        return self.check["find_errors"](catalog, evaluation)

    def test_find_errors_names_an_official_source_without_must_contain(self):
        source = wiring_source()
        del source["must_contain"]
        errors = self.find(wiring_catalog(source), wiring_evaluation(wiring_question()))
        self.assertEqual(["federal-page: official source has no must_contain"], errors)

    def test_find_errors_names_the_question_and_the_reference_it_cites(self):
        catalog = wiring_catalog(wiring_source(), wiring_reference())
        evaluation = wiring_evaluation(wiring_question(sources=["federal-page", "reference-page"]))
        errors = self.find(catalog, evaluation)
        self.assertEqual(
            ["a-question: reference-page is a reference, not an official source"], errors
        )

    def test_find_errors_passes_a_question_that_cites_only_official_sources(self):
        catalog = wiring_catalog(wiring_source(), wiring_reference())
        errors = self.find(catalog, wiring_evaluation(wiring_question()))
        self.assertEqual([], errors)


if __name__ == "__main__":
    unittest.main()
