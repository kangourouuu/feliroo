import unittest

from backend.split_passage_cuts import cut_paragraph

FILLER = "w " * 700


def cut_texts(text: str) -> list[str]:
    return [text[start:end] for start, end in cut_paragraph(text, 0, len(text))]


class SentenceEndTest(unittest.TestCase):
    def test_abbreviation_ina_before_a_period_is_not_a_sentence_end(self):
        text = "Alpha one. " + FILLER + "Section 212(a)(4) of the INA. Next sentence " + "w " * 400
        self.assertEqual(cut_texts(text)[0], "Alpha one.")

    def test_single_capital_letter_before_a_period_is_not_a_sentence_end(self):
        text = "Alpha one. " + FILLER + "Part A. Next sentence " + "w " * 400
        self.assertEqual(cut_texts(text)[0], "Alpha one.")

    def test_single_digit_before_a_period_is_not_a_sentence_end(self):
        text = "Alpha one. " + FILLER + "Section 2. Next sentence " + "w " * 400
        self.assertEqual(cut_texts(text)[0], "Alpha one.")


if __name__ == "__main__":
    unittest.main()
