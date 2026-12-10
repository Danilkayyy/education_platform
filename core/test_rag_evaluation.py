import json
import unittest
from pathlib import Path

from .management.commands.evaluate_textbook_rag import _metrics, _rank


class RetrievalMetricsTests(unittest.TestCase):
    def test_metrics_use_the_requested_cutoff(self):
        result = _metrics([1, 2, 11, 0])
        self.assertEqual(result["Recall@10"], 0.5)
        self.assertEqual(result["MRR@10"], 0.375)
        self.assertEqual(result["nDCG@10"], 0.4077)
        self.assertEqual(result["n"], 4)

    def test_rank_counts_unique_pages(self):
        results = [{"page": 5}, {"page": 5}, {"page": 10}]
        self.assertEqual(_rank(results, "page", 10), 2)
        self.assertEqual(_rank(results, "page", 20), 0)

    def test_benchmark_has_40_complete_questions(self):
        fixture = Path(__file__).resolve().parents[1] / "docs" / "rag_benchmark_v1.json"
        data = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(len(data["questions"]), 40)
        self.assertTrue(all({"query", "section", "gold_page"} <= item.keys() for item in data["questions"]))
