import unittest

from evaluate_faithfulness import extract_citations


class FaithfulnessEvaluationTests(unittest.TestCase):
    def test_extracts_single_and_grouped_source_citations(self):
        answer = "Claim one [1], with support [2, 5] and another [3]."

        self.assertEqual(extract_citations(answer), [1, 2, 5, 3])

    def test_empty_or_uncited_answer_has_no_citations(self):
        self.assertEqual(extract_citations("No citation here."), [])
        self.assertEqual(extract_citations(None), [])


if __name__ == "__main__":
    unittest.main()
