from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings


class CacheCleanupTests(SimpleTestCase):
    def test_dry_run_does_not_create_active_directory_or_delete_old_cache(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            pdf = root / 'book.pdf'
            pdf.write_bytes(b'pdf')
            cache_root = root / 'cache' / 'textbook-pages'
            obsolete = cache_root / ('a' * 20)
            obsolete.mkdir(parents=True)
            (obsolete / 'page-00001.pdf').write_bytes(b'page')
            with override_settings(PRIVATE_CACHE_ROOT=str(root / 'cache')):
                with patch('core.management.commands.cleanup_textbook_cache.get_textbook_pdf_path', return_value=pdf):
                    with patch('core.management.commands.cleanup_textbook_cache.pdf_cache_version', return_value='b' * 20):
                        call_command('cleanup_textbook_cache', dry_run=True, stdout=StringIO())
            self.assertTrue(obsolete.exists())
            self.assertFalse((cache_root / ('b' * 20)).exists())
