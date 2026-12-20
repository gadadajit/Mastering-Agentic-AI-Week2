import unittest

from evaluate_retrieval import score_case


class RetrievalEvaluationTests(unittest.TestCase):
    def test_score_case_measures_rank_and_relevant_chunk_coverage(self):
        gold = {("report.pdf", 1, 1), ("report.pdf", 1, 2)}
        retrieved = [
            ("report.pdf", 1, 9),
            ("report.pdf", 1, 2),
            ("report.pdf", 1, 1),
        ]

        scores = score_case(gold, retrieved, 5)

        self.assertEqual(scores["hit"], 1)
        self.assertEqual(scores["first_rank"], 2)
        self.assertEqual(scores["reciprocal_rank"], 0.5)
        self.assertEqual(scores["precision"], 2 / 5)
        self.assertEqual(scores["recall"], 1.0)

    def test_score_case_scores_a_miss_as_zero(self):
        scores = score_case(
            {("report.pdf", 1, 1)},
            [("report.pdf", 1, 2)],
            5,
        )

        self.assertEqual(scores["hit"], 0)
        self.assertIsNone(scores["first_rank"])
        self.assertEqual(scores["reciprocal_rank"], 0.0)
        self.assertEqual(scores["precision"], 0.0)
        self.assertEqual(scores["recall"], 0.0)


if __name__ == "__main__":
    unittest.main()
