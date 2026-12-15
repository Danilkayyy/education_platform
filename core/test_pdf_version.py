from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from .views import serve_protected_pdf_page


class PdfVersionTests(SimpleTestCase):
    def request_page(self, version):
        request = RequestFactory().get('/api/pdf/page/', {'page': 1, 'version': version})
        request.user = SimpleNamespace(is_authenticated=True)
        return request

    def test_old_version_is_rejected_before_extracting(self):
        with (
            patch('core.views.check_request_origin', return_value=True),
            patch('core.views.pdf_cache_version', return_value='new'),
            patch('core.views.get_cached_page_path') as extract,
        ):
            response = serve_protected_pdf_page(self.request_page('old'))
        self.assertEqual(response.status_code, 409)
        self.assertIn('no-store', response['Cache-Control'])
        extract.assert_not_called()

    def test_change_during_extraction_is_rejected(self):
        with (
            patch('core.views.check_request_origin', return_value=True),
            patch('core.views.settings.DEBUG', False),
            patch('core.views.pdf_cache_version', return_value='old'),
            patch('core.views.get_cached_page_path', return_value=('page.pdf', 'new')),
        ):
            response = serve_protected_pdf_page(self.request_page('old'))
        self.assertEqual(response.status_code, 409)
