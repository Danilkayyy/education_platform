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


    def test_redis_failure_does_not_render_without_a_lock(self):
        from redis.exceptions import ConnectionError

        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source.pdf"
            source.write_bytes(b"source")
            with override_settings(PRIVATE_CACHE_ROOT=str(root / "cache")):
                with patch("core.pdf_security.cache.lock", side_effect=ConnectionError, create=True):
                    with patch("core.pdf_security._write_page_pdf") as write_page:
                        with self.assertRaises(PageCacheBusyError):
                            get_cached_page_path(1, str(source))
            write_page.assert_not_called()

    def test_expired_lock_does_not_discard_a_completed_page(self):
        from redis.exceptions import LockNotOwnedError

        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source.pdf"
            source.write_bytes(b"source")
            lock = Mock()
            lock.acquire.return_value = True
            lock.release.side_effect = LockNotOwnedError("expired")
            with override_settings(PRIVATE_CACHE_ROOT=str(root / "cache")):
                with patch("core.pdf_security.cache.lock", return_value=lock, create=True):
                    with patch("core.pdf_security._write_page_pdf", side_effect=lambda n, p, f: f.write(b"page")):
                        target, _ = get_cached_page_path(1, str(source))
            self.assertEqual(target.read_bytes(), b"page")

    def test_cached_page_does_not_request_a_lock(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source.pdf"
            source.write_bytes(b"source")
            lock = Mock()
            lock.acquire.return_value = True
            with override_settings(PRIVATE_CACHE_ROOT=str(root / "cache")):
                with patch("core.pdf_security.cache.lock", return_value=lock, create=True):
                    with patch("core.pdf_security._write_page_pdf", side_effect=lambda n, p, f: f.write(b"page")) as write_page:
                        first, _ = get_cached_page_path(1, str(source))
                        lock.reset_mock()
                        second, _ = get_cached_page_path(1, str(source))
            self.assertEqual(first, second)
            write_page.assert_called_once()
            lock.acquire.assert_not_called()

    def test_replaced_pdf_is_never_published_under_the_old_version(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source.pdf"
            source.write_bytes(b"old source")
            lock = Mock()
            lock.acquire.return_value = True

            def replace_source(number, path, output):
                output.write(b"page")
                source.write_bytes(b"new source with a different size")

            with override_settings(PRIVATE_CACHE_ROOT=str(root / "cache")):
                with patch("core.pdf_security.cache.lock", return_value=lock, create=True):
                    with patch("core.pdf_security._write_page_pdf", side_effect=replace_source):
                        with self.assertRaises(PageCacheBusyError):
                            get_cached_page_path(1, str(source))
            self.assertEqual(list((root / "cache").rglob("page-*.pdf")), [])
            self.assertEqual(list((root / "cache").rglob(".page-*")), [])
            lock.release.assert_called_once()

    def test_invalid_page_does_not_create_cache_directory(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source = root / "source.pdf"
            source.write_bytes(b"source")
            with override_settings(PRIVATE_CACHE_ROOT=str(root / "cache")):
                with self.assertRaises(ValueError):
                    get_cached_page_path(0, str(source))
            self.assertFalse((root / "cache").exists())
