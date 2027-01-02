import unittest
from collections import Counter

from backend.split_into_passages import split_into_passages

LIMIT = 1600
HEADER = "| Column | Limit |\n|---|---|"
WORDS_316 = " ".join(["word"] * 316)


def table(rows: int, cell: str) -> str:
    return "\n".join([HEADER] + [f"| row {index} | {cell} |" for index in range(rows)])


def paragraphs_of_500_characters() -> list[str]:
    return [f"P{index} " + " ".join(["word"] * 100) for index in range(4)]


class SplitIntoPassagesTest(unittest.TestCase):
    def assert_bodies_cover_text(self, text: str) -> list:
        passages = split_into_passages(text)
        for passage in passages:
            self.assertIn(passage.body, text)
        covered = sum((Counter(passage.body.split()) for passage in passages), Counter())
        self.assertEqual(covered, Counter(text.split()))
        return passages

    def test_bodies_are_substrings_and_each_word_is_in_one_body(self):
        text = "\n\n".join(
            [
                "# Housing",
                "Intro text.",
                "## Rent increases",
                " ".join(["rent"] * 500),
                "Short paragraph.",
                table(3, "x"),
                table(40, "y" * 50),
                "## Evictions",
                "\n".join(["line"] * 10),
                " ".join(["word"] * 700),
            ]
        )
        self.assert_bodies_cover_text(text)

    def test_text_under_a_heading_is_not_joined_to_a_later_passage(self):
        text = "## Rent increases\n\n" + WORDS_316 + "\n\nThe limit is 5%."
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual(len(passages), 2)
        self.assertEqual(passages[1].heading, "Rent increases")
        self.assertEqual(passages[1].body, "The limit is 5%.")
        for passage in passages:
            self.assertNotIn("Rent increases The limit is 5%", passage.body)

    def test_table_under_the_limit_is_one_passage(self):
        text = table(5, "x")
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual(len(passages), 1)
        self.assertEqual(passages[0].body, text)
        self.assertEqual(passages[0].table_header, "")

    def test_table_row_over_the_limit_stays_whole(self):
        big_row = "| big | " + "z" * 1700 + " |"
        text = f"{HEADER}\n| row 1 | a |\n{big_row}\n| row 3 | b |"
        passages = self.assert_bodies_cover_text(text)
        big = [passage for passage in passages if passage.body == big_row]
        self.assertEqual(len(big), 1)
        self.assertEqual(big[0].table_header, HEADER)

    def test_paragraph_over_the_limit_is_cut_at_a_line_end(self):
        line = " ".join(["x" * 9] * 9)
        text = "\n".join([line] * 30)
        passages = self.assert_bodies_cover_text(text)
        self.assertGreater(len(passages), 1)
        for passage in passages:
            self.assertTrue(all(row == line for row in passage.body.split("\n")))

    def test_paragraph_over_the_limit_is_cut_at_a_sentence_end_without_a_line_end(self):
        text = " ".join(["This is one sentence."] * 200)
        passages = self.assert_bodies_cover_text(text)
        self.assertGreater(len(passages), 1)
        for passage in passages[:-1]:
            self.assertTrue(passage.body.endswith("."))

    def test_paragraph_over_the_limit_is_cut_at_a_space_without_a_sentence_end(self):
        text = " ".join(["word"] * 800)
        passages = self.assert_bodies_cover_text(text)
        self.assertGreater(len(passages), 1)
        for passage in passages:
            self.assertEqual(set(passage.body.split()), {"word"})

    def test_section_over_the_limit_is_cut_between_paragraphs(self):
        paragraphs = paragraphs_of_500_characters()
        text = "## Housing\n\n" + "\n\n".join(paragraphs)
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual(len(passages), 2)
        for passage in passages:
            for chunk in passage.body.split("\n\n"):
                self.assertTrue(chunk == "## Housing" or chunk in paragraphs, chunk[:40])

    def test_page_without_headings_has_empty_heading_and_is_cut_by_paragraph(self):
        paragraphs = paragraphs_of_500_characters()
        passages = self.assert_bodies_cover_text("\n\n".join(paragraphs))
        self.assertEqual(len(passages), 2)
        for passage in passages:
            self.assertEqual(passage.heading, "")
            for chunk in passage.body.split("\n\n"):
                self.assertIn(chunk, paragraphs)

    def test_each_heading_starts_a_new_passage(self):
        text = "## Rent increases\n\nRent text.\n\n## Evictions\n\nEviction text."
        self.assertLess(len(text), LIMIT)
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual(
            [passage.body for passage in passages],
            ["## Rent increases\n\nRent text.", "## Evictions\n\nEviction text."],
        )

    def test_subheading_under_a_section_with_text_starts_a_new_passage(self):
        text = "## Housing\n\nHousing text.\n\n### Rent increases\n\nRent text."
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual(
            [passage.body for passage in passages],
            ["## Housing\n\nHousing text.", "### Rent increases\n\nRent text."],
        )
        self.assertEqual(passages[1].heading, "Housing > Rent increases")

    def test_empty_heading_stays_with_the_next_heading(self):
        text = "# Housing\n\n## Rent increases\n\nRent text."
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual(len(passages), 1)
        self.assertEqual(passages[0].body, text)
        self.assertEqual(passages[0].heading, "Housing")

    def test_heading_without_text_at_the_end_is_its_own_passage(self):
        text = "## Housing\n\nHousing text.\n\n## Empty"
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual(
            [passage.body for passage in passages], ["## Housing\n\nHousing text.", "## Empty"]
        )

    def test_table_with_only_an_oversized_header_stays_whole(self):
        text = f"| {'h' * 1700} |\n|---|"
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual([passage.body for passage in passages], [text])

    def test_paragraphs_starting_with_unicode_spaces_keep_their_words(self):
        text = "Intro text.\n\n\u00a0The limit is 5%.\n\n\u2009Thin space paragraph."
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual([passage.body for passage in passages], [text])

    def test_underlined_headings_set_the_heading_path(self):
        text = "Housing\n=\n\nHousing text.\n\nRent increases\n-----\n\nRent text."
        passages = self.assert_bodies_cover_text(text)
        self.assertEqual(
            [(passage.heading, passage.body) for passage in passages],
            [
                ("Housing", "Housing\n=\n\nHousing text."),
                ("Housing > Rent increases", "Rent increases\n-----\n\nRent text."),
            ],
        )

    def test_heading_of_the_same_level_replaces_the_earlier_one_in_the_path(self):
        text = "# Housing\n\n## Rent\n\nRent text.\n\n## Evictions\n\nEviction text."
        self.assertEqual(self.assert_bodies_cover_text(text)[1].heading, "Housing > Evictions")

    def test_underline_with_other_characters_is_not_a_heading(self):
        text = "Intro text.\n\nHousing\n-- not an underline\n\nMore text."
        self.assertEqual(len(split_into_passages(text)), 1)

    def test_heading_stays_with_the_first_paragraph_after_it(self):
        text = "## Rent increases\n\n" + " ".join(["word"] * 320)
        passages = self.assert_bodies_cover_text(text)
        self.assertTrue(passages[0].body.startswith("## Rent increases\n\nword "))
        self.assertLessEqual(len(passages[0].body), LIMIT)

    def test_word_longer_than_the_limit_is_not_cut(self):
        passages = self.assert_bodies_cover_text("x" * 1700 + " " + "y" * 10)
        self.assertEqual([passage.body for passage in passages], ["x" * 1700, "y" * 10])
        passages = self.assert_bodies_cover_text("x" * 1700)
        self.assertEqual([passage.body for passage in passages], ["x" * 1700])

    def test_table_over_the_limit_is_cut_between_rows_and_keeps_its_header(self):
        text = table(40, "y" * 50)
        passages = self.assert_bodies_cover_text(text)
        self.assertGreater(len(passages), 1)
        self.assertEqual(passages[0].table_header, "")
        for passage in passages[1:]:
            self.assertEqual(passage.table_header, HEADER)
        rows = [
            line
            for passage in passages
            for line in passage.body.split("\n")
            if line.startswith("| row")
        ]
        self.assertEqual(rows, [f"| row {index} | {'y' * 50} |" for index in range(40)])


if __name__ == "__main__":
    unittest.main()
