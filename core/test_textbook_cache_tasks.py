from unittest.mock import call, patch

from django.test import TestCase

from .models import Equipment
from .tasks import prewarm_textbook_cache


class PrewarmTextbookCacheTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Equipment.objects.bulk_create([
            Equipment(name="A", is_active=True, bookmark_page=2),
            Equipment(name="B", is_active=True, bookmark_page=9),
            Equipment(name="C", is_active=True, bookmark_page=9),
            Equipment(name="D", is_active=True, bookmark_page=12),
            Equipment(name="E", is_active=False, bookmark_page=7),
        ])

    @patch("core.tasks.get_pdf_page_count", return_value=10)
    @patch("core.tasks.get_cached_page_path")
    def test_limit_is_respected_even_if_first_pages_fill_it(self, cache_page, page_count):
        self.assertEqual(prewarm_textbook_cache.run(max_pages=1), 1)
        self.assertEqual(cache_page.call_args_list, [call(1)])

    @patch("core.tasks.get_pdf_page_count", return_value=10)
    @patch("core.tasks.get_cached_page_path")
    def test_uses_distinct_active_bookmarks_inside_the_book(self, cache_page, page_count):
        self.assertEqual(prewarm_textbook_cache.run(max_pages=8), 6)
        self.assertEqual(cache_page.call_args_list, [call(page) for page in [1, 2, 3, 4, 5, 9]])

    @patch("core.tasks.get_pdf_page_count", return_value=10)
    @patch("core.tasks.get_cached_page_path")
    def test_one_unavailable_page_does_not_stop_prewarming(self, cache_page, page_count):
        from .pdf_security import PageCacheBusyError

        def warm(page):
            if page == 2:
                raise PageCacheBusyError("busy")

        cache_page.side_effect = warm
        self.assertEqual(prewarm_textbook_cache.run(max_pages=5), 4)
        self.assertEqual(cache_page.call_args_list, [call(page) for page in range(1, 6)])
