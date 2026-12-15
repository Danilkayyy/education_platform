from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase
from langchain_core.documents import Document

from .rag_index import resolve_index
from .textbook_embeddings import rebuild_chroma, source_fingerprint
import json


class IndexProvenanceTests(SimpleTestCase):
    def test_hash_changes_when_pdf_bytes_change(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'book.pdf'
            path.write_bytes(b'first')
            first = source_fingerprint(path)
            path.write_bytes(b'second')
            self.assertNotEqual(first, source_fingerprint(path))

    def test_provenance_is_saved_in_published_generation(self):
        with TemporaryDirectory() as directory:
            with patch('core.textbook_embeddings._get_embeddings'), patch(
                'core.textbook_embeddings.Chroma.from_documents'
            ) as build:
                build.return_value._collection.count.return_value = 1
                rebuild_chroma([Document(page_content='test')], Path(directory),
                               provenance={'pdf_sha256': 'abc', 'chunk_size': 1200})
            generation, _ = resolve_index(directory)
            manifest = json.loads((generation / 'rag_manifest.json').read_text(encoding='utf-8'))
            self.assertEqual(manifest['provenance']['pdf_sha256'], 'abc')
            self.assertEqual(manifest['provenance']['chunk_size'], 1200)
