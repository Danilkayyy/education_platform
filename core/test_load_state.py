from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from . import monitoring_load as load


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class LoadStateTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_status_read_does_not_release_a_claim_before_state_is_published(self):
        self.assertTrue(load.claim_active_run("first"))
        self.assertIsNone(load.get_load_test_state())
        self.assertEqual(cache.get(load.ACTIVE_RUN_KEY), "first")
        self.assertFalse(load.claim_active_run("second"))

    def test_missing_last_run_does_not_remove_active_claim(self):
        cache.set(load.LAST_RUN_KEY, "missing")
        self.assertIsNone(load.get_load_test_state())
        self.assertTrue(load.claim_active_run("new"))
        self.assertIsNone(load.get_load_test_state())
        self.assertEqual(cache.get(load.ACTIVE_RUN_KEY), "new")
