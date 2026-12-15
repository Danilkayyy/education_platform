from unittest import TestCase
from unittest.mock import Mock

from langchain_core.documents import Document

from .ai_chat import AIChatService


class DenseSearchTests(TestCase):
    def setUp(self):
        self.service = AIChatService.__new__(AIChatService)
        self.service.db = Mock()
        self.embedding = Mock()
        self.embedding.embed_query.return_value = [0.1, 0.2]
        self.document = Document(page_content="Насос", metadata={"page": 1})
        self.service._dense_documents = (self.service.db, self.embedding, {"id": self.document})
        self.service.db._collection.query.return_value = {"ids": [["id"]]}

    def test_requested_count_is_bounded_by_snapshot_size(self):
        self.assertEqual(self.service._similarity_search("насос", 50), [self.document])
        self.service.db._collection.query.assert_called_once_with(
            query_embeddings=[[0.1, 0.2]], n_results=1, include=[]
        )

    def test_empty_snapshot_and_nonpositive_limit_do_not_embed(self):
        self.assertEqual(self.service._similarity_search("насос", 0), [])
        self.service._dense_documents = (self.service.db, self.embedding, {})
        self.assertEqual(self.service._similarity_search("насос", 50), [])
        self.embedding.embed_query.assert_not_called()
        self.service.db._collection.query.assert_not_called()
