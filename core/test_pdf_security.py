from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, override_settings
from pypdf import PdfReader, PdfWriter

from .pdf_security import get_cached_page_path


class ProtectedPdfPageCacheTests(SimpleTestCase):
    def test_cache_writes_a_valid_single_page_pdf(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "source.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.add_blank_page(width=200, height=200)
            with source_path.open("wb") as source_file:
                writer.write(source_file)

            lock = Mock()
            lock.acquire.return_value = True
            with override_settings(PRIVATE_CACHE_ROOT=str(root / "private-cache")):
                with patch("core.pdf_security.cache.lock", return_value=lock):
                    page_path, version = get_cached_page_path(2, str(source_path))

            self.assertTrue(page_path.is_file())
            self.assertIn(version, str(page_path))
            self.assertEqual(len(PdfReader(str(page_path)).pages), 1)
            lock.release.assert_called_once()
