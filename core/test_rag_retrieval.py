import unittest
from unittest.mock import Mock

from .rag_retrieval import BM25Index, _tokens, document_key

try:
    from .textbook_embeddings import E5Embeddings
except ImportError:
    E5Embeddings = None


class BM25IndexTests(unittest.TestCase):
    def test_invalid_bm25_parameters_are_rejected(self):
        for k1 in (0, -1, float('nan'), float('inf'), True):
            with self.subTest(k1=k1), self.assertRaises(ValueError):
                BM25Index([], k1=k1)
        for b in (-0.1, 1.1, float('nan'), float('inf'), True):
            with self.subTest(b=b), self.assertRaises(ValueError):
                BM25Index([], b=b)
        self.assertEqual(BM25Index([], b=0).b, 0.0)
        self.assertEqual(BM25Index([], b=1).b, 1.0)

    def test_exact_equipment_terms_rank_the_matching_chunk_first(self):
        index = BM25Index(
            [
                {
                    "text": "В теплообменнике передается теплота между потоками.",
                    "metadata": {"page": 12, "section": "2.4", "chunk_index": 0},
                },
                {
                    "text": "Адсорбер очищает газ при контакте с твердым адсорбентом.",
                    "metadata": {
                        "page": 85,
                        "section": "5.2",
                        "title": "Адсорберы",
                        "chunk_index": 0,
                    },
                },
            ]
        )

        results = index.search("Как работает адсорбер?", k=2)

        self.assertTrue(results)
        self.assertEqual(results[0]["metadata"]["page"], 85)

    def test_standard_code_matches_when_query_omits_revision_year(self):
        index = BM25Index([
            {"text": "ГОСТ 12.2.003-91 устанавливает общие требования безопасности.",
             "metadata": {"page": 12}},
            {"text": "Требования к насосам и компрессорам.",
             "metadata": {"page": 13}},
        ])

        result = index.search("ГОСТ 12.2.003", k=1)

        self.assertEqual(result[0]["metadata"]["page"], 12)
        self.assertIn("12.2.003-91", result[0]["text"])

    def test_russian_inflections_match_in_the_lexical_index(self):
        index = BM25Index([
            {"text": "Обечайка корпуса аппарата изготовлена из стали.",
             "metadata": {"page": 21}},
            {"text": "Насос перемещает жидкость по трубопроводу.",
             "metadata": {"page": 22}},
        ])

        result = index.search("обечайки аппарата", k=1)

        self.assertEqual(result[0]["metadata"]["page"], 21)

    def test_engineering_designations_keep_their_exact_tokens(self):
        tokens = _tokens("Сталь 08Х18Н10Т по ГОСТ 12.2.003-91")

        self.assertIn("08х18н10т", tokens)
        self.assertIn("12.2.003-91", tokens)
        self.assertIn("12.2.003", tokens)

    def test_heading_metadata_is_searchable(self):
        index = BM25Index(
            [
                {
                    "text": "Основные сведения о конструкции и назначении.",
                    "metadata": {
                        "page": 31,
                        "title": "Центрифуги и сепараторы",
                        "chunk_index": 0,
                    },
                }
            ]
        )

        self.assertEqual(index.search("сепараторы", k=1)[0]["metadata"]["page"], 31)

    def test_empty_or_unmatched_queries_return_no_results(self):
        index = BM25Index([{"text": "Насосы и компрессоры", "metadata": {}}])

        self.assertEqual(index.search("и в на", k=5), [])
        self.assertEqual(index.search("экзотермическая", k=5), [])

    def test_document_key_is_stable_across_integer_page_types(self):
        first = document_key("chunk", {"page": 5, "section": "1.1", "chunk_index": 0})
        second = document_key("chunk", {"page": 5.0, "section": "1.1", "chunk_index": 0})

        self.assertEqual(first, second)

    def test_duplicate_identity_does_not_inflate_scores_or_corpus_statistics(self):
        document = {"text": "Насос подает жидкость.", "metadata": {"page": 18, "chunk_index": 0}}
        other = {"text": "Компрессор сжимает газ.", "metadata": {"page": 19, "chunk_index": 0}}
        baseline = BM25Index([document, other])
        duplicated = BM25Index([document, document, other])

        self.assertEqual(duplicated.count, baseline.count)
        self.assertEqual(duplicated.document_frequencies, baseline.document_frequencies)
        self.assertEqual(duplicated.search("насос", k=2), baseline.search("насос", k=2))

    def test_conflicting_identity_keeps_first_document(self):
        metadata = {"page": 18, "chunk_index": 0}
        with self.assertLogs("core.rag_retrieval", level="WARNING"):
            index = BM25Index([
                {"text": "Насос подает жидкость.", "metadata": metadata},
                {"text": "Компрессор сжимает газ.", "metadata": metadata},
            ])
        self.assertEqual(index.count, 1)
        self.assertEqual(index.search("компрессор"), [])
        self.assertEqual(index.search("насос")[0]["text"], "Насос подает жидкость.")

    def test_collection_adapter_loads_documents_and_metadata(self):
        collection = Mock()
        collection.get.return_value = {
            "ids": ["id-1"],
            "documents": ["Насос подает жидкость."],
            "metadatas": [{"page": 18, "chunk_index": 0}],
        }

        index = BM25Index.from_collection(collection)

        self.assertEqual(index.count, 1)
        self.assertEqual(index.search("насос", k=1)[0]["metadata"]["page"], 18)

    def test_payload_with_misaligned_arrays_is_rejected(self):
        payload = {
            "ids": ["id-1", "id-2"],
            "documents": ["Насос подает жидкость."],
            "metadatas": [{"page": 18}, {"page": 19}],
        }

        with self.assertRaises(ValueError):
            BM25Index.from_payload(payload)


class E5EmbeddingTests(unittest.TestCase):
    @unittest.skipIf(E5Embeddings is None, "LangChain dependencies are not installed")
    def test_documents_and_queries_receive_distinct_prefixes(self):
        embedding = E5Embeddings.__new__(E5Embeddings)
        embedding._encoder = Mock()
        embedding._encoder.embed_documents.side_effect = lambda texts: texts
        embedding._encoder.embed_query.side_effect = lambda text: text

        self.assertEqual(embedding.embed_documents(["текст", "passage: готово"]), [
            "passage: текст",
            "passage: готово",
        ])
        self.assertEqual(embedding.embed_query("вопрос"), "query: вопрос")
        self.assertEqual(embedding.embed_queries(["вопрос"]), ["query: вопрос"])


if __name__ == "__main__":
    unittest.main()
