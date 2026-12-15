import json
from io import BytesIO
from unittest.mock import patch

from django.test import SimpleTestCase

from .monitoring import _prometheus_request, _prometheus_alerts


class PrometheusPayloadTests(SimpleTestCase):
    def test_malformed_payload_is_reported_as_unavailable(self):
        for payload in ([], {'status': 'success', 'data': []},
                        {'status': 'success', 'data': {'result': [None]}}):
            with self.subTest(payload=payload), patch(
                'core.monitoring.urlopen', return_value=BytesIO(json.dumps(payload).encode())
            ):
                with self.assertRaises(ValueError):
                    _prometheus_request('/api/v1/query', {'query': 'up'})

    def test_malformed_alert_list_is_rejected(self):
        payload = {'status': 'success', 'data': {'alerts': [None]}}
        with patch('core.monitoring.urlopen', return_value=BytesIO(json.dumps(payload).encode())):
            with self.assertRaises(ValueError):
                _prometheus_alerts()
