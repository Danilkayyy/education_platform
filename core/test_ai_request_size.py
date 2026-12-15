from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import RequestDataTooBig
from django.test import RequestFactory, SimpleTestCase

from .views import ai_ask


class AiRequestSizeTests(SimpleTestCase):
    def test_large_declared_body_is_rejected(self):
        request = RequestFactory().post('/ai/ask/', data='{}', content_type='application/json',
                                        CONTENT_LENGTH='999999')
        request.user = SimpleNamespace(is_authenticated=True)
        self.assertEqual(ai_ask(request).status_code, 413)

    def test_django_upload_limit_returns_413(self):
        request = RequestFactory().post('/ai/ask/', data='{}', content_type='application/json')
        request.user = SimpleNamespace(is_authenticated=True)
        with patch.object(type(request), 'body', new_callable=property,
                          fget=lambda self: (_ for _ in ()).throw(RequestDataTooBig())):
            self.assertEqual(ai_ask(request).status_code, 413)
