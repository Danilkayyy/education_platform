from unittest.mock import patch

from django.test import SimpleTestCase

from .monitoring import _prometheus_alerts


class PrometheusAlertValidationTests(SimpleTestCase):
    def test_malformed_labels_do_not_break_sorting(self):
        data = {'alerts': [
            {'labels': {'alertname': None, 'severity': []}},
            {'labels': {'alertname': 'Database', 'severity': 'critical'}},
        ]}
        with patch('core.monitoring._prometheus_data', return_value=data):
            _, alerts = _prometheus_alerts()
        self.assertEqual([item['name'] for item in alerts], ['Database', 'Alert'])
        self.assertEqual(alerts[1]['severity'], 'warning')
