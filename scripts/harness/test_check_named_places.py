import unicodedata
import unittest

from test_check_conversations import ConversationTestCase, talk, turn


class CitiesOnlyTests(ConversationTestCase):
    def test_also_about_a_place_that_is_not_a_city_is_refused(self):
        for place, name, text in (
            ("us-ca-sacramento-county", "Sacramento County", "And in Sacramento County?"),
            ("us-ca-santa-clara", "Santa Clara County", "And in Santa Clara County?"),
            ("us-ca", "California", "And in California?"),
        ):
            with self.subTest(place=place):
                error = f"also_about {name} is not a city"
                self.assert_second_turn(error, question=text, also_about=[place])

    def test_an_unknown_place_is_reported_once(self):
        self.assert_second_turn("unknown jurisdiction", also_about=["us-ca-davis"])


class LongerPlaceNameTests(ConversationTestCase):
    def test_another_place_with_a_longer_name_does_not_name_the_city(self):
        for city, name, text in (
            ("us-ca-sacramento", "Sacramento", "And in West Sacramento?"),
            ("us-ca-sacramento", "Sacramento", "Còn ở west  sacramento thì sao?"),
            ("us-ca-elk-grove", "Elk Grove", "And in Elk Grove Village?"),
            ("us-ca-san-jose", "San José", "And in San José del Cabo?"),
        ):
            with self.subTest(text=text):
                error = f"text does not name {name}"
                self.assert_second_turn(error, question=text, also_about=[city])

    def test_a_part_of_the_city_or_the_city_next_to_the_other_place_names_it(self):
        for city, text in (
            ("us-ca-sacramento", "Not West Sacramento, what about Sacramento?"),
            ("us-ca-sacramento", "And in East Sacramento?"),
            ("us-ca-san-jose", "And in West San Jose?"),
            ("us-ca-san-jose", "Còn ở East San Jose thì sao?"),
        ):
            with self.subTest(text=text):
                second = turn("talk-2", question=text, also_about=[city])
                self.assertEqual([], self.errors(talk(turn(), second)))


class CountyWordTests(ConversationTestCase):
    def test_county_does_not_name_the_city(self):
        for text in (
            "Còn ở quận Sacramento thì sao?",
            "Còn ở hạt Sacramento thì sao?",
            "Còn ở quận hạt Sacramento thì sao?",
            "Quận Sacramento thì sao?",
            "Hạt Sacramento thì sao?",
            unicodedata.normalize("NFD", "Còn ở quận Sacramento thì sao?"),
            unicodedata.normalize("NFD", "Còn ở hạt Sacramento thì sao?"),
            unicodedata.normalize("NFD", "Còn ở quận hạt Sacramento thì sao?"),
            "QUẬN  HẠT  SACRAMENTO?",
            "con o quan hat sacramento thi sao",
            "And in Sacramento County?",
            "And in the County of Sacramento?",
        ):
            with self.subTest(text=text):
                self.assertEqual([], self.errors(talk(turn(), turn("talk-2", question=text))))
                error = "text does not name Sacramento"
                self.assert_second_turn(error, question=text, also_about=["us-ca-sacramento"])

    def test_other_words_that_end_like_the_county_word_leave_the_city_named(self):
        for text in (
            "Cơ quan Sacramento nào giúp tôi?",
            "Có gì liên quan Sacramento không?",
            "Lãnh sự quán Sacramento ở đâu?",
            "co quan sacramento nao giup toi",
            "Mức phạt Sacramento là bao nhiêu?",
            "Quận hạt Sacramento hay thành phố Sacramento?",
        ):
            with self.subTest(text=text):
                second = turn("talk-2", question=text, also_about=["us-ca-sacramento"])
                self.assertEqual([], self.errors(talk(turn(), second)))
                error = "text names Sacramento, but also_about does not list it"
                self.assert_second_turn(error, question=text)


class CityThatIsNotListedTests(ConversationTestCase):
    def test_turn_that_names_another_city_must_list_it(self):
        profile = {"jurisdiction": "us-ca-elk-grove"}
        for text in ("And in San Jose?", "Còn ở San José thì sao?"):
            with self.subTest(text=text):
                second = turn("talk-2", question=text, profile=profile)
                self.assertEqual(
                    ["talk-2: text names San José, but also_about does not list it"],
                    self.errors(talk(turn(profile=profile), second)),
                )

    def test_turn_may_name_the_own_city_of_the_user(self):
        second = turn("talk-2", question="And in San Jose?")
        self.assertEqual([], self.errors(talk(turn(), second)))


if __name__ == "__main__":
    unittest.main()
