import unittest

from backend.split_into_passages import split_into_passages
from backend.tests.test_split_into_passages import LIMIT, WORDS_316, table


class SplitIntoPassagesTablesTest(unittest.TestCase):
    def test_heading_counts_toward_the_table_size(self):
        text = "## " + "Long heading " * 10 + "\n\n" + table(24, "y" * 50)
        self.assertLessEqual(len(table(24, "y" * 50)), LIMIT)
        passages = split_into_passages(text)
        self.assertGreater(len(passages), 1)
        self.assertTrue(all(len(passage.body) <= LIMIT for passage in passages))

    def test_consecutive_headings_stay_with_the_text_after_them(self):
        text = "## Rent increases\n## Evictions\n\n" + " ".join(["word"] * 400)
        passages = split_into_passages(text)
        self.assertTrue(passages[0].body.startswith("## Rent increases\n## Evictions\n\nword "))

    def test_heading_ending_in_punctuation_stays_with_its_first_paragraph(self):
        text = "## Who is eligible?\n\n" + " ".join(["word"] * 400)
        passages = split_into_passages(text)
        self.assertTrue(passages[0].body.startswith("## Who is eligible?\n\nword "))

    def test_table_under_the_limit_is_not_split_when_the_text_before_it_overflows(self):
        intro = " ".join(["word"] * 200)
        small_table = table(10, "y" * 50)
        self.assertLessEqual(len(small_table), LIMIT)
        self.assertGreater(len(f"{intro}\n\n{small_table}"), LIMIT)
        passages = split_into_passages(f"{intro}\n\n{small_table}")
        self.assertEqual([passage.body for passage in passages], [intro, small_table])
        self.assertEqual(passages[1].table_header, "")

    def test_higher_heading_drops_the_deeper_heading_before_it_from_the_path(self):
        text = (
            "## Rent increases\n\n### Rent caps\n\nCap text.\n\n## Housing\n\n"
            + WORDS_316
            + "\n\nThe limit is 5%."
        )
        passages = split_into_passages(text)
        self.assertEqual(passages[-1].body, "The limit is 5%.")
        self.assertEqual(passages[-1].heading, "Housing")


if __name__ == "__main__":
    unittest.main()
