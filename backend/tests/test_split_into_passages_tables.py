import unittest

from backend.split_into_passages import split_into_passages
from backend.tests.test_split_into_passages import HEADER, LIMIT, WORDS_316, table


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

    def test_period_after_us_or_a_single_capital_letter_is_not_a_sentence_end(self):
        text = (
            " ".join(["word"] * 100)
            + " this rule does not prevent U.S. citizens "
            + " ".join(["word"] * 400)
        )
        passages = split_into_passages(text)
        self.assertGreater(len(passages), 1)
        for passage in passages[:-1]:
            self.assertFalse(passage.body.endswith("U.S."), passage.body[-40:])

    def test_period_after_a_citation_abbreviation_is_not_a_sentence_end(self):
        text = " ".join(["word"] * 100) + " see [8 U.S.C. 1182(a)(4)] " + " ".join(["word"] * 400)
        passages = split_into_passages(text)
        self.assertGreater(len(passages), 1)
        for passage in passages[:-1]:
            self.assertFalse(passage.body.endswith("U.S.C."), passage.body[-40:])

    def test_label_stays_with_the_text_after_it(self):
        text = "*Response:*\n" + " ".join(["word"] * 400)
        passages = split_into_passages(text)
        self.assertGreater(len(passages), 1)
        self.assertTrue(passages[0].body.startswith("*Response:*\nword "))
        self.assertFalse(any(passage.body == "*Response:*" for passage in passages))

    def test_label_at_the_end_of_a_passage_moves_to_the_next_passage(self):
        text = " ".join(["word"] * 300) + "\n*Response:*\n" + " ".join(["word"] * 300)
        passages = split_into_passages(text)
        self.assertGreater(len(passages), 1)
        for passage in passages[:-1]:
            self.assertFalse(passage.body.endswith("*Response:*"), passage.body[-40:])

    def test_question_row_stays_in_the_passage_with_the_next_row(self):
        question_row = f"| **Can I apply for this benefit?** | {'x' * 700} |"
        answer_row = f"| Yes | {'y' * 1000} |"
        text = f"{HEADER}\n{question_row}\n{answer_row}"
        self.assertGreater(len(text), LIMIT)
        passages = split_into_passages(text)
        for passage in passages:
            self.assertFalse(passage.body.endswith(question_row))
        self.assertTrue(
            any(question_row in passage.body and answer_row in passage.body for passage in passages)
        )

    def test_empty_heading_takes_the_path_of_the_higher_heading_after_it(self):
        text = "# San Jose\n\n## Rent cap\n\nRent text.\n\n### Notes\n\n# Sacramento\n\nSacramento text."
        passages = split_into_passages(text)
        self.assertEqual(passages[-1].body, "### Notes\n\n# Sacramento\n\nSacramento text.")
        self.assertEqual(passages[-1].heading, "Sacramento")

    def test_intro_line_above_a_long_table_gives_every_table_passage_the_header(self):
        for separator in ("\n", "\n\n"):
            with self.subTest(separator=repr(separator)):
                passages = split_into_passages("Income limits:" + separator + table(40, "y" * 50))
                table_passages = [passage for passage in passages if "\n|" in "\n" + passage.body]
                self.assertGreater(len(table_passages), 1)
                for passage in table_passages:
                    self.assertTrue(passage.table_header)


if __name__ == "__main__":
    unittest.main()
