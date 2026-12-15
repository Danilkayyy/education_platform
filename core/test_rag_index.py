import tempfile
import threading
from pathlib import Path
from unittest.mock import Mock, patch

from django.test import SimpleTestCase
from langchain_core.documents import Document

from .ai_chat import AIChatService
from .rag_index import publish_index, resolve_index
from .textbook_embeddings import rebuild_chroma


class IndexPublicationTests(SimpleTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "index"
        self.generation = "a" * 32

    def make_generation(self):
        path = self.root / "generations" / self.generation
        path.mkdir(parents=True)
        (path / "rag_manifest.json").write_text("{}", encoding="utf-8")
        return path

    def test_legacy_and_published_generations(self):
        self.assertEqual(resolve_index(self.root), (self.root, "legacy"))
        path = self.make_generation()
        publish_index(self.root, self.generation)
        self.assertEqual(resolve_index(self.root), (path, self.generation))
        self.assertEqual((self.root / "CURRENT").read_text().strip(), self.generation)

    def test_rejects_invalid_and_incomplete_generations(self):
        with self.assertRaises(ValueError):
            publish_index(self.root, "../outside")
        with self.assertRaises(FileNotFoundError):
            publish_index(self.root, self.generation)
        self.root.mkdir()
        (self.root / "CURRENT").write_text("../outside")
        with self.assertRaises(ValueError):
            resolve_index(self.root)

    def test_failed_build_preserves_published_generation(self):
        path = self.make_generation()
        publish_index(self.root, self.generation)
        with patch("core.textbook_embeddings._get_embeddings"), patch(
            "core.textbook_embeddings.Chroma.from_documents"
        ) as build:
            build.return_value._collection.count.return_value = 0
            with self.assertRaises(RuntimeError):
                rebuild_chroma([Document(page_content="test")], self.root)
        self.assertEqual(resolve_index(self.root), (path, self.generation))
        self.assertEqual(list((self.root / "generations").iterdir()), [path])

    def test_successful_build_publishes_separate_generation(self):
        old = self.make_generation()
        publish_index(self.root, self.generation)
        with patch("core.textbook_embeddings._get_embeddings"), patch(
            "core.textbook_embeddings.Chroma.from_documents"
        ) as build:
            build.return_value._collection.count.return_value = 1
            self.assertEqual(rebuild_chroma([Document(page_content="test")], self.root), 1)
        path, version = resolve_index(self.root)
        self.assertNotEqual(version, self.generation)
        self.assertTrue(old.is_dir())
        self.assertTrue((path / "rag_manifest.json").is_file())

    def test_reader_refreshes_only_when_generation_changes(self):
        path = self.make_generation()
        service = AIChatService.__new__(AIChatService)
        service.chroma_dir = str(self.root)
        service._index_lock = threading.RLock()
        service._index_version = "legacy"
        service._load_chroma = Mock(return_value=True)
        service._load_toc = Mock()
        publish_index(self.root, self.generation)
        service._refresh_index()
        service._load_chroma.assert_called_once()
        service._load_toc.assert_called_once()
        service._index_version = self.generation
        service._refresh_index()
        service._load_chroma.assert_called_once()

    def test_failed_index_refresh_keeps_previous_table_of_contents(self):
        self.make_generation()
        publish_index(self.root, self.generation)
        service = AIChatService.__new__(AIChatService)
        service.chroma_dir = str(self.root)
        service._index_version = "legacy"
        service._load_chroma = Mock(return_value=False)
        service._load_toc = Mock()
        service._refresh_index()
        service._load_toc.assert_not_called()
