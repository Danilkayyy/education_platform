from unittest.mock import patch

from django.test import SimpleTestCase

from .rag_reranker import reranker_config


class RerankerConfigTests(SimpleTestCase):
    def test_invalid_values_use_runtime_defaults(self):
        with patch.dict('os.environ', {
            'RAG_RERANKER_CANDIDATES': 'invalid',
            'RAG_RERANKER_MAX_LENGTH': '9999',
            'RAG_RERANKER_CPU_THREADS': '0',
        }):
            config = reranker_config()
        self.assertEqual(config['candidate_limit'], 40)
        self.assertEqual(config['candidate_pool'], 100)
        self.assertEqual(config['max_length'], 512)
        self.assertEqual(config['cpu_threads'], 1)
