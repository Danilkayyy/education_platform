from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from .monitoring import monitoring_metrics


class MonitoringCacheHeaderTests(SimpleTestCase):
    def test_metrics_are_not_stored_by_browser_or_proxy(self):
        request = RequestFactory().get('/admin/monitoring/data/')
        request.user = SimpleNamespace(is_superuser=True)
        with patch('core.monitoring._live_metrics', return_value={'cpu_current': 1}):
            response = monitoring_metrics(request)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn('private', response['Cache-Control'])
