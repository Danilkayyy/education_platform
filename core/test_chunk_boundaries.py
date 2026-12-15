from django.test import SimpleTestCase

from .textbook_embeddings import _chunk_paragraphs


class ChunkBoundaryTests(SimpleTestCase):
    def test_long_paragraph_prefers_word_boundaries(self):
        chunks = _chunk_paragraphs(['one two three four five six seven eight'], 16, 5)
        self.assertTrue(all(len(chunk) <= 16 for chunk in chunks))
        self.assertTrue(all(word in 'one two three four five six seven eight'
                            for chunk in chunks for word in chunk.split()))
        self.assertTrue(chunks[-1].endswith('eight'))
        self.assertIn('three', ' '.join(chunks))

    def test_unbroken_text_still_makes_progress(self):
        chunks = _chunk_paragraphs(['abcdefghij'], 4, 3)
        self.assertEqual(chunks[0], 'abcd')
        self.assertEqual(chunks[-1], 'ghij')
        self.assertLessEqual(len(chunks), 10)
