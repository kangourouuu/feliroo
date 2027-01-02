import unittest

from backend.split_into_passages import QUESTION_ROW, split_into_passages
from backend.tests.test_split_into_passages import HEADER, LIMIT, WORDS_316, table

SHORT_HEADER = "| Q | A |\n| --- | --- |"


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
        answer_row = f"| Yes | {'y' * 700} |"
        last_row = f"| Last | {'z' * 800} |"
        text = f"{HEADER}\n{question_row}\n{answer_row}\n{last_row}"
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

    def test_intro_line_above_a_long_table_gives_only_the_continuation_parts_the_header(self):
        for separator in ("\n", "\n\n"):
            with self.subTest(separator=repr(separator)):
                passages = split_into_passages("Income limits:" + separator + table(40, "y" * 50))
                table_passages = [passage for passage in passages if "\n|" in "\n" + passage.body]
                self.assertGreater(len(table_passages), 1)
                self.assertEqual(table_passages[0].table_header, "")
                for passage in table_passages[1:]:
                    self.assertEqual(passage.table_header, HEADER)

    def test_row_without_a_leading_pipe_stays_in_its_table(self):
        rows = [f"| row {index} | {'y' * 50} |" for index in range(1, 41)]
        rows[2] = " **3.** | text |"
        passages = split_into_passages("\n".join([SHORT_HEADER, *rows]))
        self.assertGreater(len(passages), 1)
        self.assertTrue(any(" **3.** | text |" in passage.body for passage in passages))
        for passage in passages:
            self.assertIn(passage.table_header, ("", SHORT_HEADER))
            self.assertTrue(SHORT_HEADER in passage.body or passage.table_header == SHORT_HEADER)

    def test_question_rows_are_joined_only_up_to_the_limit(self):
        rows = [f"| **Question {index}?** | answer {index} {'x' * 300} |" for index in range(40)]
        passages = split_into_passages("\n".join([SHORT_HEADER, *rows]))
        longest = max(len(passage.body) for passage in passages)
        self.assertLessEqual(longest, LIMIT)
        self.assertGreater(longest, LIMIT - 400)
        question_lines = [
            line
            for passage in passages
            for line in passage.body.split("\n")
            if line.startswith("| **Question")
        ]
        self.assertEqual(question_lines, rows)

    def test_first_part_of_a_table_after_text_has_no_table_header(self):
        passages = split_into_passages("## Limits\n\nIntro.\n\n" + table(40, "y" * 50))
        first_part_index = next(i for i, passage in enumerate(passages) if HEADER in passage.body)
        self.assertEqual(passages[first_part_index].table_header, "")
        self.assertEqual(passages[first_part_index].body.count(HEADER), 1)
        continuation = passages[first_part_index + 1 :]
        self.assertGreater(len(continuation), 0)
        for passage in continuation:
            self.assertEqual(passage.table_header, HEADER)

    def test_first_part_of_a_table_under_a_heading_has_no_table_header(self):
        passages = split_into_passages("## Limits\n\n" + table(40, "y" * 50))
        self.assertEqual(passages[0].table_header, "")
        self.assertEqual(passages[0].body.count(HEADER), 1)
        for passage in passages[1:]:
            self.assertEqual(passage.table_header, HEADER)

    def test_text_under_a_heading_does_not_take_a_later_higher_heading(self):
        text = (
            "# San Jose\n\nIntro.\n\n## Rent cap\n\nThe San Jose limit is 5%."
            "\n\n# Sacramento\n\nSacramento text."
        )
        passages = split_into_passages(text)
        rent_passage = next(passage for passage in passages if "The San Jose limit" in passage.body)
        self.assertEqual(rent_passage.heading, "San Jose > Rent cap")
        self.assertEqual(passages[-1].body, "# Sacramento\n\nSacramento text.")
        self.assertEqual(passages[-1].heading, "Sacramento")

    def test_empty_headings_before_a_higher_heading_take_its_path(self):
        text = (
            "# San Jose\n\n## Rent cap\n\nRent text.\n\n### Notes\n\n### More"
            "\n\n# Sacramento\n\nSacramento text."
        )
        passages = split_into_passages(text)
        self.assertEqual(
            passages[-1].body, "### Notes\n\n### More\n\n# Sacramento\n\nSacramento text."
        )
        self.assertEqual(passages[-1].heading, "Sacramento")

    def test_link_with_a_question_mark_in_its_url_is_not_a_question_row(self):
        self.assertIsNone(
            QUESTION_ROW.search(
                "| **1.** | [Link](codes_displaySection.xhtml?lawCode=LAB) | answer |"
            )
        )
        self.assertIsNone(
            QUESTION_ROW.search("| **[Link](codes_displaySection.xhtml?lawCode=LAB)** | answer |")
        )
        self.assertIsNotNone(QUESTION_ROW.search("| **Question?** | answer |"))


if __name__ == "__main__":
    unittest.main()
