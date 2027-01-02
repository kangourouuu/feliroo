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


if __name__ == "__main__":
    unittest.main()
