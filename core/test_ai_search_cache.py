import os
import threading
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from langchain_core.documents import Document

from .ai_chat import AIChatService


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
)
class TextbookSearchCacheTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.service = AIChatService.__new__(AIChatService)
        self.service.db = object()
        self.service._index_lock = threading.RLock()
        self.service._refresh_index = Mock()
        self.service.bm25 = None
        self.service._dense_documents = None
        self.service._query_variants = Mock(side_effect=lambda query: [query])
        self.service._similarity_search = Mock(
            return_value=[
                Document(
                    page_content="A textbook excerpt",
                    metadata={
                        "page": 12,
                        "chapter": "1",
                        "section": "1.1",
                        "title": "Section 1.1",
                    },
                )
            ]
        )

    def test_repeated_query_uses_cached_results_and_returns_a_copy(self):
        with patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows):
            first = self.service._search("What is adsorption?")
            first[0]["text"] = "mutated by caller"
            second = self.service._search("What is adsorption?")

        self.assertEqual(self.service._similarity_search.call_count, 1)
        self.assertEqual(second[0]["text"], "A textbook excerpt")

    def test_candidate_count_is_part_of_cache_key(self):
        with patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows):
            self.service._search("What is adsorption?", k=10)
            self.service._search("What is adsorption?", k=5)

        self.assertEqual(self.service._similarity_search.call_count, 2)

    def test_reranker_mode_is_part_of_cache_key(self):
        with patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows):
            with patch.dict(os.environ, {"RAG_RERANKER_ENABLED": "0"}):
                self.service._search("What is adsorption?")
            with patch.dict(os.environ, {"RAG_RERANKER_ENABLED": "1"}):
                self.service._search("What is adsorption?")

        self.assertEqual(self.service._similarity_search.call_count, 2)

    def test_index_generation_is_part_of_cache_key(self):
        with patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows):
            self.service._index_version = "first"
            self.service._search("What is adsorption?")
            self.service._index_version = "second"
            self.service._search("What is adsorption?")

        self.assertEqual(self.service._similarity_search.call_count, 2)

    def test_configured_reranker_pool_is_not_truncated_to_fifty(self):
        documents = [
            Document(page_content=f"Excerpt {index}", metadata={"page": index + 1})
            for index in range(75)
        ]
        self.service._similarity_search.return_value = documents
        with (
            patch.dict(os.environ, {
                "RAG_RERANKER_CANDIDATES": "75",
                "RAG_RERANKER_CANDIDATE_POOL": "75",
            }),
            patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows) as rerank,
        ):
            self.service._search("pool size test", k=10)

        self.service._similarity_search.assert_called_once_with("pool size test", k=75)
        self.assertEqual(len(rerank.call_args.args[1]), 75)

    def test_benchmark_can_bypass_search_cache(self):
        with patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows):
            self.service._search("насос", use_cache=False)
            self.service._search("насос", use_cache=False)
            self.service._search("насос")
        self.assertEqual(self.service._similarity_search.call_count, 3)

    def test_search_profile_records_only_executed_stages(self):
        timings = {}
        with patch("core.ai_chat.rerank_results", side_effect=lambda query, rows: rows):
            self.service._search("насос", timings=timings)
            cached_timings = {}
            self.service._search("насос", timings=cached_timings)
        self.assertIn("dense", timings)
        self.assertIn("rerank", timings)
        self.assertNotIn("lexical", timings)
        self.assertTrue(all(value >= 0 for value in timings.values()))
        self.assertEqual(cached_timings, {})
