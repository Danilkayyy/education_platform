from copy import deepcopy

from django.test import SimpleTestCase

from .rag_report_comparison import compare_rag_reports


class RagReportComparisonTests(SimpleTestCase):
    def reports(self):
        profile = {
            "benchmark_sha256": "benchmark",
            "index_generation": "index-v1",
            "index_vectors": 1329,
            "queries": 2,
            "reranker_model": "model",
            "reranker_revision": "revision",
            "max_length": 192,
            "cpu_threads": 1,
            "batch_size": 32,
            "retrieval_profile": {"rrf_constant": 3},
            "candidate_pool": 100,
            "candidate_policy": "first-hybrid-ranked-chunk-per-page",
            "reranker_weight": 0.75,
            "search_cache_enabled": False,
            "reranker_used_queries": 2,
            "reranked_retrieval_latency_ms": {"p95": 1000},
        }
        reference = {
            **profile,
            "candidate_limit": 40,
            "query_diagnostics": [
                {"index": 1, "query": "q1", "target": {"page": 11},
                 "baseline": {"page_rank": 0, "section_rank": 3},
                 "reranked": {"page_rank": 0, "section_rank": 2}, "latency_ms": 1000},
                {"index": 2, "query": "q2", "target": {"page": 22},
                 "baseline": {"page_rank": 5, "section_rank": 5},
                 "reranked": {"page_rank": 5, "section_rank": 4}, "latency_ms": 2000},
            ],
        }
        candidate = deepcopy(reference)
        candidate["candidate_limit"] = 50
        candidate["reranked_retrieval_latency_ms"] = {"p95": 1800}
        candidate["query_diagnostics"][0]["reranked"]["page_rank"] = 40
        for row in candidate["query_diagnostics"]:
            row["latency_ms"] += 800
        return reference, candidate

    def test_comparison_bootstraps_paired_queries_and_reports_latency(self):
        reference, candidate = self.reports()
        result = compare_rag_reports(reference, candidate, samples=1000, seed=3)
        recall = result["metrics"]["reranked.page_rank.Recall@50"]
        self.assertEqual(recall["mean_delta"], 0.5)
        self.assertEqual(recall["ci_low"], 0.0)
        self.assertEqual(recall["ci_high"], 1.0)
        self.assertEqual(result["latency_ms"]["delta_p95"], 800)
        interval = result["latency_ms"]["paired_p95_bootstrap"]
        self.assertEqual(interval["delta"], 800)
        self.assertEqual(interval["ci_low"], 800)
        self.assertEqual(interval["ci_high"], 800)
        self.assertEqual(result["delta_convention"], "candidate minus reference")

    def test_rejects_mismatched_labels_or_profiles(self):
        reference, candidate = self.reports()
        candidate["query_diagnostics"][0]["target"]["page"] = 99
        with self.assertRaisesRegex(ValueError, "question order or labels"):
            compare_rag_reports(reference, candidate, samples=10)
        reference, candidate = self.reports()
        candidate["candidate_pool"] = 200
        with self.assertRaisesRegex(ValueError, "retrieval settings"):
            compare_rag_reports(reference, candidate, samples=10)

    def test_requires_uncached_complete_diagnostics(self):
        reference, candidate = self.reports()
        candidate["search_cache_enabled"] = True
        with self.assertRaisesRegex(ValueError, "disable the search cache"):
            compare_rag_reports(reference, candidate, samples=10)
        reference, candidate = self.reports()
        candidate.pop("query_diagnostics")
        with self.assertRaisesRegex(ValueError, "--include-diagnostics"):
            compare_rag_reports(reference, candidate, samples=10)
