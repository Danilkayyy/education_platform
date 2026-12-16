import unittest
from unittest.mock import patch

from .rag_reranker import rerank_results, reranker_config


class RerankResultsTests(unittest.TestCase):
    def test_reranks_candidates_and_keeps_best_chunk_per_page(self):
        results = [
            {"page": 1, "section": "1.1", "text": "first page-one chunk"},
            {"page": 2, "section": "1.2", "text": "page two"},
            {"page": 1, "section": "1.1", "text": "best page-one chunk"},
            {"page": 3, "section": "1.3", "text": "page three"},
        ]
        scores = [0.2, 0.9, 0.8, 0.1]

        ranked = rerank_results(
            "question",
            results,
            predictor=lambda pairs: scores,
            enabled=True,
        )

        self.assertEqual([item["page"] for item in ranked], [2, 1, 3])
        self.assertEqual(ranked[1]["text"], "best page-one chunk")
        self.assertEqual([item["_rerank_rank"] for item in ranked], [1, 2, 3])
        self.assertGreater(ranked[0]["_rrf_score"], ranked[1]["_rrf_score"])

    def test_zero_weight_keeps_hybrid_page_order(self):
        results = [
            {"page": 1, "text": "first"},
            {"page": 2, "text": "second"},
            {"page": 3, "text": "third"},
        ]

        with patch.dict("os.environ", {"RAG_RERANKER_WEIGHT": "0"}):
            ranked = rerank_results(
                "question",
                results,
                predictor=lambda pairs: [0.1, 0.9, 0.3],
                enabled=True,
            )

        self.assertEqual([item["page"] for item in ranked], [1, 2, 3])

    def test_equal_fused_scores_keep_the_first_stage_tiebreak(self):
        results = [
            {"page": 1, "text": "first"},
            {"page": 2, "text": "second"},
            {"page": 3, "text": "third"},
        ]

        with patch.dict("os.environ", {"RAG_RERANKER_WEIGHT": "0.5"}):
            ranked = rerank_results(
                "question",
                results,
                predictor=lambda pairs: [0.2, 0.9, 0.1],
                enabled=True,
            )

        self.assertEqual([item["page"] for item in ranked], [1, 2, 3])
        self.assertEqual([item["_rerank_rank"] for item in ranked], [1, 2, 3])

    def test_default_fusion_weight_matches_benchmarked_configuration(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(reranker_config()["weight"], 0.75)

    def test_invalid_fusion_weight_uses_safe_default(self):
        with patch.dict("os.environ", {"RAG_RERANKER_WEIGHT": "nan"}):
            self.assertEqual(reranker_config()["weight"], 0.75)

    def test_chunks_without_page_metadata_are_not_collapsed(self):
        results = [{"text": "a"}, {"text": "b"}]

        ranked = rerank_results(
            "question",
            results,
            predictor=lambda pairs: [0.1, 0.2],
            enabled=True,
        )

        self.assertEqual([item["text"] for item in ranked], ["b", "a"])

    def test_disabled_reranker_returns_original_results(self):
        results = [{"page": 1, "text": "a"}, {"page": 2, "text": "b"}]

        ranked = rerank_results(
            "question",
            results,
            predictor=lambda pairs: self.fail("predictor must not run"),
            enabled=False,
        )

        self.assertIs(ranked, results)

    def test_predictor_error_falls_back_to_hybrid_order(self):
        results = [{"page": 1, "text": "a"}, {"page": 2, "text": "b"}]

        with self.assertLogs("core.rag_reranker", level="WARNING"):
            ranked = rerank_results(
                "question",
                results,
                predictor=lambda pairs: (_ for _ in ()).throw(RuntimeError("failed")),
                enabled=True,
            )

        self.assertIs(ranked, results)


if __name__ == "__main__":
    unittest.main()
