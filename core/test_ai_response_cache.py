from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from .views import ai_job_status


class AiResponseCacheTests(SimpleTestCase):
    def test_job_status_is_never_cached(self):
        request = RequestFactory().get('/ai/jobs/example/')
        request.user = SimpleNamespace(is_authenticated=True)
        with patch('core.views.AIJob.objects') as objects:
            objects.filter.return_value.first.return_value = None
            response = ai_job_status(request, 'example')
        self.assertEqual(response.status_code, 404)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn('private', response['Cache-Control'])
