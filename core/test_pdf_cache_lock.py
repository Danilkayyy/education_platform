from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import RequestFactory, SimpleTestCase, override_settings

from .pdf_security import PageCacheBusyError, get_cached_page_path
from .views import serve_protected_pdf_page


class PdfPageCacheLockTests(SimpleTestCase):
    def test_lock_timeout_does_not_start_a_duplicate_pdf_render(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "source.pdf"
            source_path.write_bytes(b"placeholder PDF source")

            lock = Mock()
            lock.acquire.return_value = False
            with override_settings(PRIVATE_CACHE_ROOT=str(root / "private-cache")):
                with patch("core.pdf_security.cache.lock", return_value=lock):
                    with patch("core.pdf_security._write_page_pdf") as write_page:
                        with self.assertRaises(PageCacheBusyError):
                            get_cached_page_path(1, str(source_path))

            write_page.assert_not_called()
            lock.release.assert_not_called()

    @override_settings(DEBUG=False)
    def test_endpoint_returns_retryable_status_when_cache_lock_times_out(self):
        request = RequestFactory().get("/api/pdf/page/?page=1")
        request.user = SimpleNamespace(is_authenticated=True)

        with patch("core.views.check_request_origin", return_value=True):
            with patch(
                "core.views.get_cached_page_path",
                side_effect=PageCacheBusyError,
            ):
                response = serve_protected_pdf_page(request)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response["Retry-After"], "1")
        self.assertEqual(response["Cache-Control"], "no-store, no-cache, must-revalidate, max-age=0")
