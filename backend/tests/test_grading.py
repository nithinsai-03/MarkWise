import unittest

from app.grading import QUESTIONS, Review, award, suggest, suggested_matches


class SampleGradingTests(unittest.TestCase):
    def test_matches_inline_and_separate_labels_across_pages(self):
        pages = {
            1: [{"text": "SCIENCE ANSWER SHEET"}, {"text": "Q2. Chlorophyll"}],
            2: [{"text": "Q1."}, {"text": "(B) Photosynthesis"}, {"text": "Q3. Explanation"}],
        }
        matches = suggested_matches(pages)
        answer, source, _ = suggest(matches["Q2"])
        self.assertEqual(answer, "Chlorophyll")
        self.assertEqual((source.page, source.region), (1, 1))
        answer, source, _ = suggest(matches["Q1"])
        self.assertEqual(answer, "(B) Photosynthesis")
        self.assertEqual((source.page, source.region), (2, 1))

    def test_leaves_duplicate_or_multiline_blocks_unmatched(self):
        match_sets = [
            ["Q1. B", "Q1. C"],
            ["Q1.", "B", "C"],
            ["Q1.", "Q2. Chlorophyll"],
        ]
        for texts in match_sets:
            with self.subTest(texts=texts):
                matches = suggested_matches({1: [{"text": text} for text in texts]})
                answer, source, _ = suggest(matches["Q1"])
                self.assertEqual(answer, "")
                self.assertIsNone(source)

    def test_awards_exact_choice_or_agreeing_option_text(self):
        question = QUESTIONS[0]
        for answer in ("B", "(b)", "B. Photosynthesis", "Photosynthesis"):
            with self.subTest(answer=answer):
                self.assertEqual(award(question, Review(status="confirmed", answer=answer)), 1)
        self.assertEqual(award(question, Review(status="confirmed", answer="A")), 0)
        for answer in ("B / C", "A. Photosynthesis", "B. Photosyuthesis"):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                award(question, Review(status="confirmed", answer=answer))

    def test_fill_in_normalization_and_review_status(self):
        question = QUESTIONS[1]
        self.assertEqual(award(question, Review(status="confirmed", answer=" CHLOROPHYLL. ")), 1)
        self.assertEqual(award(question, Review(status="confirmed", answer="chlorophyl")), 0)
        self.assertEqual(award(question, Review(status="blank")), 0)
        self.assertIsNone(award(question, Review(status="pending", answer="chlorophyll")))


if __name__ == "__main__":
    unittest.main()
