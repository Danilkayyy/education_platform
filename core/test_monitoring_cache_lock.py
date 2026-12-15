from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from .monitoring import _live_metrics


class MonitoringCacheLockTests(SimpleTestCase):
    def test_concurrent_poll_uses_previous_metrics(self):
        cache = Mock()
        cache.get.side_effect = [None, {'cpu_current': 20}]
        cache.lock.return_value.acquire.return_value = False
        with patch('core.monitoring.cache', cache), patch('core.monitoring._load_live_metrics') as load:
            result = _live_metrics()
        self.assertEqual(result['cpu_current'], 20)
        self.assertTrue(result['metrics_stale'])
        load.assert_not_called()

    def test_owner_releases_lock_after_refresh(self):
        cache = Mock()
        cache.get.return_value = None
        cache.lock.return_value.acquire.return_value = True
        with patch('core.monitoring.cache', cache), patch('core.monitoring._load_live_metrics', return_value={'cpu_current': 10}):
            self.assertEqual(_live_metrics(), {'cpu_current': 10})
        cache.lock.return_value.release.assert_called_once()
