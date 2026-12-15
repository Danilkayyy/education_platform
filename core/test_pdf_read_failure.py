from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase
from redis.exceptions import ConnectionError

from .pdf_security import get_pdf_page_count
from .views import serve_protected_pdf_page


class PdfReadFailureTests(SimpleTestCase):
    def test_corrupt_pdf_is_reported_as_unavailable(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "broken.pdf"
            source.write_bytes(b"not a PDF")
            with patch("core.pdf_security.cache.get", return_value=None):
                self.assertEqual(get_pdf_page_count(str(source)), 0)

    def test_cache_outage_does_not_prevent_counting(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "book.pdf"
            source.write_bytes(b"placeholder")
            with (
                patch("core.pdf_security.cache.get", side_effect=ConnectionError()),
                patch("core.pdf_security.cache.set", side_effect=ConnectionError()),
                patch("core.pdf_security._get_pdf_reader", return_value=SimpleNamespace(pages=[1, 2])),
            ):
                self.assertEqual(get_pdf_page_count(str(source)), 2)

    def test_unreadable_pdf_returns_retryable_response(self):
        from pypdf.errors import PdfReadError
        request = RequestFactory().get("/api/pdf/page/?page=1")
        request.user = SimpleNamespace(is_authenticated=True)
        with (
            patch("core.views.check_request_origin", return_value=True),
            patch("core.views.settings.DEBUG", False),
            patch("core.views.get_cached_page_path", side_effect=PdfReadError()),
        ):
            response = serve_protected_pdf_page(request)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response["Retry-After"], "5")
        self.assertEqual(response["Cache-Control"], "no-store, no-cache, must-revalidate, max-age=0")
