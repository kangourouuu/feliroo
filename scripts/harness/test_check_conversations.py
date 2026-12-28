import unittest
from pathlib import Path

import yaml
from test_check_sources_and_questions import (
    wiring_catalog,
    wiring_evaluation,
    wiring_question,
    wiring_reference,
    wiring_source,
)
from test_check_sources_report import MainTestCase, load_script, page

DATA = Path(__file__).resolve().parents[2] / "data"
BAD_SPLIT = "talk: split must be tune or held-out"
BAD_LENGTH = "talk: a conversation has 2 to 4 turns"


def read_data(name):
    return yaml.safe_load((DATA / f"{name}.yaml").read_text(encoding="utf-8"))


def turn(name="talk-1", **changes):
    evaluated = wiring_question(id=name, language="en", question="How soon?") | changes
    if "split" not in changes:
        del evaluated["split"]
    return evaluated


def referral(name="talk-2", **changes):
    refused = turn(name, expect="refer", help="legal", question="What should I argue?")
    del refused["must_include"]
    return refused | {"must_not_include": ["An argument"]} | changes


def talk(*turns, **changes):
    turns = list(turns) or [turn(), turn("talk-2")]
    return {"id": "talk", "split": "tune", "turns": turns} | changes


def numbered(count):
    return talk(*[turn(f"talk-{n}") for n in range(count)])


def without(row, field):
    return {key: value for key, value in row.items() if key != field}


class ConversationTestCase(unittest.TestCase):
    def errors(self, *conversations, sources=(), questions=()):
        catalog = read_data("sources") | {"topics": ["housing"]}
        catalog["sources"] = [wiring_source(), *sources]
        rules = load_script().conversation_rules
        evaluation = wiring_evaluation(*questions)
        return rules.find_conversation_errors(catalog, evaluation, list(conversations))

    def assert_second_turn(self, error, **changes):
        conversation = talk(turn(), turn("talk-2", **changes))
        self.assertEqual([f"talk-2: {error}"], self.errors(conversation))


class TurnRuleTests(ConversationTestCase):
    def test_valid_conversation_passes_in_either_split_with_two_to_four_turns(self):
        for conversation in (talk(), talk(split="held-out"), numbered(4)):
            self.assertEqual([], self.errors(conversation))

    def test_english_and_vietnamese_referral_turns_pass_without_question_vi(self):
        vietnamese = referral("talk-3", language="vi", question="Tôi nên trình bày ra sao?")
        self.assertEqual([], self.errors(talk(turn(), referral(), vietnamese)))

    def test_turn_follows_the_question_rules(self):
        self.assert_second_turn("answer has no facts", must_include=[])
        self.assert_second_turn("unknown field must_inculde", must_inculde=["a"])

    def test_turn_may_not_list_a_reference(self):
        second = turn("talk-2", sources=["reference-page"])
        self.assertEqual(
            ["talk-2: reference-page is a reference, not an official source"],
            self.errors(talk(turn(), second), sources=[wiring_reference()]),
        )

    def test_turn_needs_a_language_and_takes_no_second_text(self):
        silent = talk(turn(), without(turn("talk-2"), "language"))
        self.assertEqual(["talk-2: turn has no language"], self.errors(silent))
        self.assert_second_turn("a turn has one text, not question_vi", question_vi="Bao lâu?")

    def test_turn_with_a_source_outside_its_cities_is_refused(self):
        outside = page("elk-grove-page", jurisdiction="us-ca-elk-grove")
        second = turn("talk-2", sources=["elk-grove-page"])
        self.assertEqual(
            ["talk-2: elk-grove-page is outside the user's location"],
            self.errors(talk(turn(), second), sources=[outside]),
        )


class NamedCityTests(ConversationTestCase):
    def test_text_that_does_not_name_the_city_is_refused(self):
        for city, name, text in (
            ("us-ca-elk-grove", "Elk Grove", "And there?"),
            ("us-ca-elk-grove", "Elk Grove", "Còn ở đó thì sao?"),
            ("us-ca-elk-grove", "Elk Grove", "And Elk Groveland?"),
            ("us-ca-sacramento", "Sacramento", "Sacramento County?"),
            ("us-ca-sacramento", "Sacramento", "The county of Sacramento?"),
            ("us-ca-sacramento", "Sacramento", "Còn quận Sacramento thì sao?"),
        ):
            with self.subTest(text=text):
                error = f"text does not name {name}"
                self.assert_second_turn(error, question=text, also_about=[city])

    def test_city_is_named_in_either_language_with_or_without_accents(self):
        for city, text in (
            ("us-ca-elk-grove", "Còn ở Elk Grove thì sao?"),
            ("us-ca-elk-grove", "con o elk  grove thi sao"),
            ("us-ca-san-jose", "And in San Jose?"),
            ("us-ca-san-jose", "Còn ở San José thì sao?"),
            ("us-ca-san-jose", "SAN JOSE, then?"),
            ("us-ca-sacramento", "What about Sacramento's rule?"),
        ):
            with self.subTest(text=text):
                second = turn("talk-2", question=text, also_about=[city])
                self.assertEqual([], self.errors(talk(turn(), second)))

    def test_turns_may_not_move_the_user_to_another_city(self):
        second = turn("talk-2", profile={"jurisdiction": "us-ca-elk-grove"})
        self.assertEqual(["talk: turns change the user's city"], self.errors(talk(turn(), second)))


class ConversationRuleTests(ConversationTestCase):
    def test_split_on_a_turn_is_refused(self):
        self.assert_second_turn("split belongs to the conversation", split="tune")

    def test_bad_split_field_or_turn_count_is_refused(self):
        for conversation, error in (
            (without(talk(), "split"), BAD_SPLIT),
            (talk(split="held_out"), BAD_SPLIT),
            (talk(topic="housing"), "talk: unknown field topic"),
            (numbered(1), BAD_LENGTH),
            (numbered(5), BAD_LENGTH),
            (without(talk(), "turns"), BAD_LENGTH),
        ):
            with self.subTest(error=error):
                self.assertEqual([error], self.errors(conversation))

    def test_repeated_id_is_refused_across_conversations_and_questions(self):
        for name, conversations, questions in (
            ("talk-1", [talk(turn(), turn())], []),
            ("talk-1", [talk()], [wiring_question(id="talk-1")]),
            ("talk", [talk()], [wiring_question(id="talk")]),
            ("talk", [talk(), talk(turn("other-1"), turn("other-2"))], []),
            ("talk", [talk(turn("talk"), turn("talk-2"))], []),
        ):
            with self.subTest(name=name, questions=len(questions)):
                self.assertEqual(
                    [f"duplicate id across conversations and questions: {name}"],
                    self.errors(*conversations, questions=questions),
                )


class MainTests(MainTestCase):
    def run_with(self, conversations, *sources):
        text = yaml.safe_dump({"conversations": conversations}, allow_unicode=True)
        (self.data / "eval-conversations.yaml").write_text(text, encoding="utf-8")
        catalog = wiring_catalog(page("federal-page"), *sources)
        return self.run_main(catalog, wiring_evaluation(wiring_question()))

    def test_conversations_and_turns_are_counted_and_their_sources_are_used(self):
        second = turn("talk-2", sources=["talk-page"])
        code, output = self.run_with([talk(turn(), second)], page("talk-page"))
        self.assertIsNone(code)
        lines = output.splitlines()
        self.assertIn("1 conversations, 2 turns", lines)
        self.assertIn("1 questions {'answer': 1}", lines)
        self.assertIn("unused sources: none", lines)

    def test_bad_conversation_stops_the_check(self):
        self.assertEqual((BAD_LENGTH, ""), self.run_with([talk(turn())]))

    def test_due_turn_and_unread_turn_are_listed(self):
        changes = {"sources": ["unread-page"], "changes_on": load_script().date(2026, 12, 1)}
        conversation = talk(turn(), turn("talk-2") | changes)
        code, output = self.run_with([conversation], page("unread-page", access="blocked"))
        self.assertIsNone(code)
        self.assertIn("talk-2: How soon?", output.splitlines())
        self.assertIn("due for recheck today: ['talk-2']", output.splitlines())


class CommittedDataTests(unittest.TestCase):
    def test_the_committed_conversations_pass(self):
        script = load_script()
        catalog, evaluation = read_data("sources"), read_data("eval-questions")
        conversations = read_data("eval-conversations")["conversations"]
        rules = script.conversation_rules
        self.assertEqual([], script.find_errors(catalog, evaluation))
        self.assertEqual([], rules.find_conversation_errors(catalog, evaluation, conversations))
        self.assertEqual(12, len(conversations))


if __name__ == "__main__":
    unittest.main()
