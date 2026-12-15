import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase

from .rag_index import resolve_index


class ManageTextbookIndexTests(SimpleTestCase):
    def make_generation(self, root, name):
        directory = root / 'generations' / name
        directory.mkdir(parents=True)
        (directory / 'chroma.sqlite3').write_bytes(b'fixture')
        (directory / 'rag_manifest.json').write_text(json.dumps({
            'embedding_model': 'fixture', 'document_prefix': 'passage: ',
            'query_prefix': 'query: ', 'collection': 'textbook', 'vectors': 3,
        }), encoding='utf-8')
        return directory

    def test_preview_does_not_change_current_generation(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_generation(root, 'a' * 32)
            output = StringIO()
            call_command('manage_textbook_index', root=str(root), activate='a' * 32, stdout=output)
            self.assertFalse(json.loads(output.getvalue())['applied'])
            self.assertFalse((root / 'CURRENT').exists())

    def test_apply_publishes_only_valid_generation(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = self.make_generation(root, 'a' * 32)
            call_command('manage_textbook_index', root=str(root), activate='a' * 32,
                         apply=True, stdout=StringIO())
            self.assertEqual(resolve_index(root), (directory, 'a' * 32))
            with self.assertRaises(CommandError):
                call_command('manage_textbook_index', root=str(root), activate='../other', apply=True)

    def test_missing_database_is_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = self.make_generation(root, 'b' * 32)
            (directory / 'chroma.sqlite3').unlink()
            with self.assertRaises(CommandError):
                call_command('manage_textbook_index', root=str(root), activate='b' * 32, apply=True)
            self.assertFalse((root / 'CURRENT').exists())
