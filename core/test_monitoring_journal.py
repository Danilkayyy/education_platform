from concurrent.futures import ThreadPoolExecutor
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from . import monitoring_load as load


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class JournalTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_redacts_credentials_in_new_and_legacy_events(self):
        secret = "sk-abcdefghijklmnop"
        load.add_journal_event("error", "AI", f"Authorization: Bearer {secret} password=secret123")
        cache.set(load.JOURNAL_KEY, [{"source": "legacy", "message": f"token={secret}"}])
        message = load.journal_events()[0]["message"]
        self.assertNotIn(secret, message)
        self.assertIn("[скрыто]", message)
        self.assertNotIn(secret, load.safe_exception_details("request", ValueError(secret)))

    def test_concurrent_events_are_not_lost(self):
        with ThreadPoolExecutor(max_workers=12) as pool:
            outcomes = list(pool.map(lambda i: load.add_journal_event("info", "test", str(i)), range(80)))
        self.assertTrue(all(outcomes))
        self.assertEqual(len(load.journal_events()), 80)

    def test_redacts_url_credentials_and_bearer_values(self):
        result = load.safe_exception_details("request", ValueError("https://user:pass@example.org Bearer abc123"))
        self.assertNotIn("pass", result)
        self.assertNotIn("abc123", result)
