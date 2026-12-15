from unittest.mock import patch

from django.db import OperationalError
from django.test import SimpleTestCase
from redis.exceptions import ConnectionError

from .views import readiness


class ReadinessTests(SimpleTestCase):
    def test_database_failure_returns_unavailable(self):
        from django.test import RequestFactory
        with patch('core.views.connection') as db:
            db.cursor.side_effect = OperationalError()
            response = readiness(RequestFactory().get('/health/ready/'))
        self.assertEqual(response.status_code, 503)
        self.assertIn('no-store', response['Cache-Control'])

    def test_cache_failure_returns_unavailable(self):
        from django.test import RequestFactory
        with patch('core.views.connection'), patch('core.views.cache') as cache:
            cache.get.side_effect = ConnectionError()
            response = readiness(RequestFactory().get('/health/ready/'))
        self.assertEqual(response.status_code, 503)

    def test_ready_when_dependencies_respond(self):
        from django.test import RequestFactory
        with patch('core.views.connection'), patch('core.views.cache'):
            response = readiness(RequestFactory().get('/health/ready/'))
        self.assertEqual(response.status_code, 200)
