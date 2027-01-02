import unittest

from backend.split_into_passages import split_into_passages
from backend.tests.test_split_into_passages import HEADER

SHORT_HEADER = "| Q | A |\n| --- | --- |"


class SplitIntoPassagesPathsAndRowsTest(unittest.TestCase):
    def test_each_passage_keeps_the_heading_path_of_its_own_section(self):
        text = (
            "# San Jose\n\nIntro.\n\n## Rent cap\n\nThe San Jose limit is 5%."
            "\n\n# Sacramento\n\nSacramento text."
        )
        passages = split_into_passages(text)
        self.assertEqual(
            [passage.heading for passage in passages],
            ["San Jose", "San Jose > Rent cap", "Sacramento"],
        )

    def test_empty_heading_followed_by_a_higher_heading_adds_nothing_to_the_path(self):
        passages = split_into_passages("# San Jose\n\n# Sacramento\n\nSacramento text.")
        self.assertEqual([passage.heading for passage in passages], ["Sacramento"])

    def test_passage_under_empty_headings_takes_the_heading_it_leads_to(self):
        text = (
            "# San Jose\n\nIntro.\n\n## Notes\n\n### More\n\n"
            "# Sacramento\n\nThe Sacramento limit is 10%."
        )
        passages = split_into_passages(text)
        self.assertEqual(passages[-1].heading, "Sacramento")

    def test_heading_without_text_adds_nothing_to_the_path(self):
        passages = split_into_passages("## Housing\n\nHousing text.\n\n## Empty")
        self.assertEqual(passages[-1].heading, "Housing")

    def test_table_row_of_about_4700_characters_stays_whole_with_the_header(self):
        row = f"| **Can I apply for this benefit?** | {'x' * 4700} |"
        passages = split_into_passages(f"{HEADER}\n{row}")
        self.assertEqual([passage.body for passage in passages], [f"{HEADER}\n{row}"])

    def test_table_split_between_rows_keeps_each_question_with_its_answer(self):
        pairs = [
            (f"| **Question {index}?** | {'q' * 300} |", f"| Answer {index} | {'a' * 300} |")
            for index in range(20)
        ]
        text = "\n".join([SHORT_HEADER, *(row for pair in pairs for row in pair)])
        passages = split_into_passages(text)
        self.assertGreater(len(passages), 1)
        for question, answer in pairs:
            owners = [passage for passage in passages if question in passage.body]
            self.assertEqual(len(owners), 1)
            self.assertIn(f"{question}\n{answer}", owners[0].body)


if __name__ == "__main__":
    unittest.main()
