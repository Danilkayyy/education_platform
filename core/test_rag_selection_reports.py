from pathlib import Path
from tempfile import TemporaryDirectory
import json

from django.test import SimpleTestCase

from .management.commands.select_rag_configuration import read_points


class RagSelectionReportTests(SimpleTestCase):
    def report(self, count):
        return {
            'benchmark_sha256': 'hash', 'index_generation': 'generation', 'index_vectors': 100,
            'queries': 40, 'reranker_model': 'model', 'reranker_revision': 'revision',
            'max_length': 192, 'cpu_threads': 2, 'batch_size': 32, 'retrieval_profile': {},
            'search_cache_enabled': False, 'reranker_used_queries': 40, 'candidate_limit': count, 'candidate_pool': 100,
            'candidate_policy': 'first-hybrid-ranked-chunk-per-page', 'reranker_weight': .75,
            'reranked_page': {'all': {'n': 40, 'Recall@10': .85, 'MRR@10': .6, 'nDCG@10': .7}},
            'reranked_retrieval_latency_ms': {'p95': 2000},
        }

    def test_incompatible_reports_are_rejected(self):
        with TemporaryDirectory() as directory:
            first, second = Path(directory) / 'a.json', Path(directory) / 'b.json'
            first.write_text(json.dumps(self.report(20)), encoding='utf-8')
            other = self.report(50)
            other['index_generation'] = 'different'
            second.write_text(json.dumps(other), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'different'):
                read_points([first, second])

    def test_different_candidate_pool_or_fusion_weight_is_rejected(self):
        for field, value in (("candidate_pool", 150), ("reranker_weight", 0.5), ("candidate_policy", "all-chunks")):
            with self.subTest(field=field), TemporaryDirectory() as directory:
                first, second = Path(directory) / "a.json", Path(directory) / "b.json"
                first.write_text(json.dumps(self.report(40)), encoding="utf-8")
                other = self.report(50)
                other[field] = value
                second.write_text(json.dumps(other), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "different"):
                    read_points([first, second])

    def test_cached_or_incomplete_runs_are_rejected(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'report.json'
            report = self.report(50)
            report['reranker_used_queries'] = 39
            path.write_text(json.dumps(report), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'reranker'):
                read_points([path])
