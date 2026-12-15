from unittest.mock import Mock, patch
from threading import RLock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from langchain_core.documents import Document

from .ai_chat import AIChatService


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class HybridDegradationTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.service = AIChatService.__new__(AIChatService)
        self.service.db = object()
        self.service._index_lock = RLock()
        self.service._refresh_index = Mock()
        self.service._query_variants = Mock(side_effect=lambda query: [query])
        self.service._similarity_search = Mock(return_value=[
            Document(page_content="Насос подает жидкость.", metadata={"page": 1})
        ])
        self.service.bm25 = Mock()
        self.service.bm25.search.return_value = [
            {"text": "Насос создает давление.", "metadata": {"page": 2}}
        ]

    @patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows)
    def test_dense_failure_uses_lexical_and_does_not_cache_partial_results(self, _rerank):
        self.service._similarity_search.side_effect = RuntimeError()
        self.assertEqual(self.service._search("насос")[0]["page"], 2)
        self.service._similarity_search.side_effect = None
        self.assertEqual(len(self.service._search("насос")), 2)
        self.assertEqual(self.service._similarity_search.call_count, 2)

    @patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows)
    def test_lexical_failure_preserves_dense_results(self, _rerank):
        self.service.bm25.search.side_effect = RuntimeError()
        self.assertEqual(self.service._search("насос")[0]["page"], 1)

    @patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows)
    def test_lexical_search_can_run_without_dense_store(self, _rerank):
        self.service.db = None
        self.assertEqual(self.service._search("насос")[0]["page"], 2)
