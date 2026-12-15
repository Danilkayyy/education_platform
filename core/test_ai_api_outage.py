import json
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings
from redis.exceptions import ConnectionError

from .views import ai_ask, ai_status


@override_settings(DEBUG=False)
class AiApiCacheOutageTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = SimpleNamespace(is_authenticated=True, pk=42)

    def test_ask_returns_503_when_rate_limiter_is_unavailable(self):
        request = self.factory.post(
            "/api/ai/ask/", data=json.dumps({"question": "Что такое насос?"}),
            content_type="application/json",
        )
        request.user = self.user
        with patch("core.views.cache.add", side_effect=ConnectionError):
            response = ai_ask(request)
        self.assertEqual(response.status_code, 503)

    def test_status_returns_503_when_shared_cache_is_unavailable(self):
        request = self.factory.get("/api/ai/status/")
        request.user = self.user
        with patch("core.views.cache.get", side_effect=ConnectionError):
            response = ai_status(request)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.content), {"status": "error", "vectors": 0})
