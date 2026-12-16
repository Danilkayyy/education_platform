import json
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command, CommandError
from django.test import SimpleTestCase


class CompareRagReportsCommandTests(SimpleTestCase):
    def setUp(self):
        profile = {
            "benchmark_sha256": "benchmark", "index_generation": "idx",
            "index_vectors": 100, "queries": 1, "reranker_model": "m",
            "reranker_revision": "r", "max_length": 192, "cpu_threads": 1,
            "batch_size": 32, "retrieval_profile": {}, "candidate_pool": 100,
            "candidate_policy": "first-hybrid-ranked-chunk-per-page",
            "reranker_weight": 0.75, "search_cache_enabled": False,
            "reranker_used_queries": 1,
            "reranked_retrieval_latency_ms": {"p95": 1000},
        }
        diagnostic = [{
            "index": 1, "query": "q", "target": {"page": 5},
            "baseline": {"page_rank": 2, "section_rank": 2},
            "reranked": {"page_rank": 12, "section_rank": 1},
        }]
        self.reference = {**profile, "candidate_limit": 40,
                          "query_diagnostics": diagnostic}
        self.candidate = deepcopy(self.reference)
        self.candidate["candidate_limit"] = 50
        self.candidate["reranked_retrieval_latency_ms"] = {"p95": 900}
        self.candidate["query_diagnostics"][0]["reranked"]["page_rank"] = 1

    def test_command_prints_json_and_can_write_atomic_output(self):
        with TemporaryDirectory() as directory:
            first = Path(directory) / "first.json"
            second = Path(directory) / "second.json"
            output = Path(directory) / "comparison.json"
            first.write_text(json.dumps(self.reference), encoding="utf-8")
            second.write_text(json.dumps(self.candidate), encoding="utf-8")
            stdout = StringIO()
            call_command(
                "compare_textbook_rag_reports", str(first), str(second),
                "--samples", "100", "--output", str(output), stdout=stdout,
            )
            printed = json.loads(stdout.getvalue())
            written = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(printed, written)
            self.assertEqual(printed["candidate_limit"], 50)
            self.assertEqual(printed["metrics"]["reranked.page_rank.MRR@10"]["mean_delta"], 1.0)

    def test_command_rejects_incompatible_reports(self):
        with TemporaryDirectory() as directory:
            first = Path(directory) / "first.json"
            second = Path(directory) / "second.json"
            first.write_text(json.dumps(self.reference), encoding="utf-8")
            mismatch = deepcopy(self.candidate)
            mismatch["index_generation"] = "other"
            second.write_text(json.dumps(mismatch), encoding="utf-8")
            with self.assertRaises(CommandError):
                call_command("compare_textbook_rag_reports", str(first), str(second))
