import importlib
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
jurisdictions = importlib.import_module("jurisdictions")

SAN_JOSE_CHAIN = ["us-ca-san-jose", "us-ca-santa-clara", "us-ca", "us"]
SACRAMENTO_CHAIN = ["us-ca-sacramento", "us-ca-sacramento-county", "us-ca", "us"]
ELK_GROVE_CHAIN = ["us-ca-elk-grove", "us-ca-sacramento-county", "us-ca", "us"]


class JurisdictionLoadTests(unittest.TestCase):
    def test_loads_every_jurisdiction_from_sources_yaml(self):
        places = jurisdictions.load_jurisdictions()
        self.assertEqual(len(places), 7)
        self.assertEqual(
            places["us-ca-elk-grove"],
            {"level": "city", "name": "Elk Grove", "parent": "us-ca-sacramento-county"},
        )
        self.assertEqual(places["us"], {"level": "federal", "name": "United States"})


class ChainTests(unittest.TestCase):
    def setUp(self):
        self.places = jurisdictions.load_jurisdictions()

    def test_each_city_gives_its_own_four_level_chain(self):
        expected = {
            "us-ca-san-jose": SAN_JOSE_CHAIN,
            "us-ca-sacramento": SACRAMENTO_CHAIN,
            "us-ca-elk-grove": ELK_GROVE_CHAIN,
        }
        for city, chain in expected.items():
            with self.subTest(city=city):
                self.assertEqual(jurisdictions.chain(city, self.places), chain)

    def test_home_that_is_not_a_supported_city_is_refused(self):
        for home in ("us-ca-sacramento-county", "us-tx-austin"):
            with self.assertRaisesRegex(ValueError, "not a supported city"):
                jurisdictions.chain(home, self.places)


class SearchJurisdictionTests(unittest.TestCase):
    def setUp(self):
        self.places = jurisdictions.load_jurisdictions()

    def search(self, home, question):
        return jurisdictions.search_jurisdictions(home, question, self.places)

    def test_home_alone_gives_only_its_own_chain(self):
        self.assertEqual(self.search("us-ca-elk-grove", "Do I need a license?"), ELK_GROVE_CHAIN)

    def test_san_jose_named_in_question_is_added(self):
        for question in ("o San Jose", "ở San José"):
            with self.subTest(question=question):
                self.assertEqual(
                    self.search("us-ca-elk-grove", question),
                    ELK_GROVE_CHAIN + ["us-ca-san-jose", "us-ca-santa-clara"],
                )

    def test_sacramento_county_does_not_add_the_city_of_sacramento(self):
        for question in ("quận hạt Sacramento", "quan hat Sacramento", "Sacramento County"):
            with self.subTest(question=question):
                self.assertEqual(self.search("us-ca-elk-grove", question), ELK_GROVE_CHAIN)

    def test_only_the_current_question_is_read_for_city_names(self):
        self.assertEqual(
            self.search("us-ca-elk-grove", "And in San Jose?"),
            ELK_GROVE_CHAIN + ["us-ca-san-jose", "us-ca-santa-clara"],
        )
        self.assertEqual(
            self.search("us-ca-elk-grove", "OK, and for a job back where I live?"),
            ELK_GROVE_CHAIN,
        )


if __name__ == "__main__":
    unittest.main()
