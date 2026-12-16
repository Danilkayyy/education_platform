import unittest
from unittest.mock import patch

from .rag_reranker import rerank_results, reranker_config


class RerankResultsTests(unittest.TestCase):
    def test_reranks_page_diverse_candidates(self):
        results = [
            {"page": 1, "section": "1.1", "text": "first page-one chunk"},
            {"page": 2, "section": "1.2", "text": "page two"},
            {"page": 1, "section": "1.1", "text": "best page-one chunk"},
            {"page": 3, "section": "1.3", "text": "page three"},
        ]
        scores = [0.2, 0.9, 0.1]
        captured = {}

        def predictor(pairs):
            captured["pairs"] = pairs
            return scores

        ranked = rerank_results(
            "question",
            results,
            predictor=predictor,
            enabled=True,
        )

        self.assertEqual([item["page"] for item in ranked], [2, 1, 3])
        self.assertEqual(ranked[1]["text"], "first page-one chunk")
        self.assertNotIn("best page-one chunk", " ".join(pair[1] for pair in captured["pairs"]))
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

    def test_reranker_fills_candidate_limit_with_distinct_pages(self):
        results = [
            {"page": 1, "text": "page one, best hybrid chunk"},
            {"page": 1, "text": "page one, duplicate chunk"},
            *[{"page": page, "text": f"page {page}"} for page in range(2, 12)],
        ]
        captured = {}

        def predictor(pairs):
            captured["pairs"] = pairs
            return list(range(len(pairs)))

        with patch.dict("os.environ", {"RAG_RERANKER_CANDIDATES": "10", "RAG_RERANKER_CANDIDATE_POOL": "20"}):
            ranked = rerank_results("question", results, predictor=predictor, enabled=True)

        self.assertEqual(len(captured["pairs"]), 10)
        self.assertIn("page one, best hybrid chunk", captured["pairs"][0][1])
        self.assertNotIn("duplicate chunk", " ".join(pair[1] for pair in captured["pairs"]))
        ranked_pages = [row["page"] for row in ranked]
        self.assertEqual(len(ranked_pages), 10)
        self.assertEqual(set(ranked_pages), set(range(1, 11)))

    def test_candidate_pool_is_never_smaller_than_candidate_limit(self):
        with patch.dict("os.environ", {"RAG_RERANKER_CANDIDATES": "60", "RAG_RERANKER_CANDIDATE_POOL": "20"}):
            config = reranker_config()
        self.assertEqual(config["candidate_limit"], 60)
        self.assertEqual(config["candidate_pool"], 60)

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
