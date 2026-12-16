from unittest.mock import patch

from django.test import SimpleTestCase

from .ai_chat import _search_cache_key


class SearchCacheProfileTests(SimpleTestCase):
    def test_effective_reranker_configuration_changes_cache_key(self):
        with patch('core.ai_chat.reranker_config', return_value={'model': 'first'}):
            first = _search_cache_key('query', 10)
        with patch('core.ai_chat.reranker_config', return_value={'model': 'second'}):
            second = _search_cache_key('query', 10)
        self.assertNotEqual(first, second)
    def test_candidate_pool_changes_cache_key(self):
        with patch('core.ai_chat.reranker_config', return_value={'candidate_pool': 50}):
            first = _search_cache_key('query', 10)
        with patch('core.ai_chat.reranker_config', return_value={'candidate_pool': 100}):
            second = _search_cache_key('query', 10)
        self.assertNotEqual(first, second)
