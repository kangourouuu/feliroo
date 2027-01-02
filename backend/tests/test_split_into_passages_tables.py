import unittest

from backend.split_into_passages import split_into_passages
from backend.tests.test_split_into_passages import LIMIT, table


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


if __name__ == "__main__":
    unittest.main()
