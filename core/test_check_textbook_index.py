from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from io import StringIO

from .textbook_embeddings import source_fingerprint


class CheckTextbookIndexTests(SimpleTestCase):
    def test_detects_mismatched_source(self):
        with TemporaryDirectory() as directory:
            pdf = Path(directory) / 'book.pdf'
            pdf.write_bytes(b'current')
            with (
                patch('core.management.commands.check_textbook_index.resolve_index', return_value=(Path(directory), 'test')),
                patch('core.management.commands.check_textbook_index.read_index_manifest',
                      return_value={'provenance': {'pdf_sha256': 'other'}}),
                patch('core.management.commands.check_textbook_index.get_textbook_pdf_path', return_value=str(pdf)),
            ):
                with self.assertRaisesMessage(CommandError, 'does not match'):
                    call_command('check_textbook_index')

    def test_accepts_matching_source(self):
        with TemporaryDirectory() as directory:
            pdf = Path(directory) / 'book.pdf'
            pdf.write_bytes(b'current')
            output = StringIO()
            with (
                patch('core.management.commands.check_textbook_index.resolve_index', return_value=(Path(directory), 'test')),
                patch('core.management.commands.check_textbook_index.read_index_manifest',
                      return_value={'provenance': {'pdf_sha256': source_fingerprint(pdf)}}),
                patch('core.management.commands.check_textbook_index.get_textbook_pdf_path', return_value=str(pdf)),
            ):
                call_command('check_textbook_index', stdout=output)
            self.assertIn('matches', output.getvalue())
