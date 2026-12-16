import json
import unittest
from pathlib import Path

from .management.commands.evaluate_textbook_rag import (
    _metrics, _query_diagnostic, _rank,
)


class RetrievalMetricsTests(unittest.TestCase):
    def test_metrics_use_the_requested_cutoff(self):
        result = _metrics([1, 2, 11, 0])
        self.assertEqual(result["Recall@10"], 0.5)
        self.assertEqual(result["Recall@50"], 0.75)
        self.assertEqual(result["Recall@100"], 0.75)
        self.assertEqual(result["MRR@10"], 0.375)
        self.assertEqual(result["nDCG@10"], 0.4077)
        self.assertEqual(result["n"], 4)

    def test_empty_metrics_keep_candidate_cutoff_fields(self):
        self.assertEqual(_metrics([]), {
            "Recall@10": 0.0, "Recall@50": 0.0, "Recall@100": 0.0,
            "MRR@10": 0.0, "nDCG@10": 0.0, "n": 0,
        })

    def test_rank_counts_unique_pages(self):
        results = [{"page": 5}, {"page": 5}, {"page": 10}]
        self.assertEqual(_rank(results, "page", 10), 2)
        self.assertEqual(_rank(results, "page", 20), 0)

    def test_query_diagnostic_exposes_ranks_and_metadata_without_chunk_text(self):
        item = {"query": "как работает узел?", "section": "4.2", "gold_page": 12}
        baseline = [
            {"page": 11, "chapter": "Глава 4", "section": "4.1", "text": "private text"},
            {"page": 12, "chapter": "Глава 4", "section": "4.2", "chunk_index": 3},
        ]
        reranked = [
            {"page": 12, "chapter": "Глава 4", "section": "4.2", "chunk_index": 3, "_rerank_rank": 1},
        ]

        detail = _query_diagnostic(7, item, baseline, reranked)

        self.assertEqual(detail["index"], 7)
        self.assertEqual(detail["baseline"]["page_rank"], 2)
        self.assertEqual(detail["baseline"]["section_rank"], 2)
        self.assertEqual(detail["reranked"]["page_rank"], 1)
        self.assertEqual(detail["reranked"]["top_hits"][0]["_rerank_rank"], 1)
        self.assertNotIn("text", detail["baseline"]["top_hits"][0])

    def test_benchmark_has_40_complete_questions(self):
        fixture = Path(__file__).resolve().parents[1] / "docs" / "rag_benchmark_v1.json"
        data = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertEqual(len(data["questions"]), 40)
        self.assertTrue(all({"query", "section", "gold_page"} <= item.keys() for item in data["questions"]))
