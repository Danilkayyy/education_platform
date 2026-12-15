from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase
from langchain_core.documents import Document

from .rag_index import resolve_index
from .textbook_embeddings import rebuild_chroma
import json


class IndexTocTests(SimpleTestCase):
    def test_toc_is_published_with_its_generation(self):
        with TemporaryDirectory() as directory:
            with patch('core.textbook_embeddings._get_embeddings'), patch(
                'core.textbook_embeddings.Chroma.from_documents'
            ) as build:
                build.return_value._collection.count.return_value = 1
                rebuild_chroma([Document(page_content='test')], Path(directory),
                               toc_metadata={'chapters': {'1': 'First'}})
            generation, _ = resolve_index(directory)
            toc = json.loads((generation / 'toc_metadata.json').read_text(encoding='utf-8'))
            self.assertEqual(toc['chapters']['1'], 'First')

    def test_failed_toc_write_does_not_publish_staging_index(self):
        with TemporaryDirectory() as directory:
            with patch('core.textbook_embeddings._get_embeddings'), patch(
                'core.textbook_embeddings.Chroma.from_documents'
            ) as build, patch('core.textbook_embeddings.save_toc_metadata', side_effect=OSError('full')):
                build.return_value._collection.count.return_value = 1
                with self.assertRaises(OSError):
                    rebuild_chroma([Document(page_content='test')], Path(directory), toc_metadata={})
            self.assertFalse((Path(directory) / 'CURRENT').exists())
            self.assertEqual(list((Path(directory) / 'generations').iterdir()), [])
