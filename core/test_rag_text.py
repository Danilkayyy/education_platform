from django.test import SimpleTestCase

from .rag_text import truncate_context


class ContextTruncationTests(SimpleTestCase):
    def test_prefers_complete_sentence_near_limit(self):
        text = "Насос перемещает жидкость. " + "Корпус содержит рабочее колесо. " * 4
        self.assertEqual(truncate_context(text, 40), "Насос перемещает жидкость.")

    def test_uses_word_boundary_when_sentence_is_long(self):
        self.assertEqual(truncate_context("Длинное описание устройства насоса", 20), "Длинное описание")

    def test_short_and_empty_inputs(self):
        self.assertEqual(truncate_context("Текст", 10), "Текст")
        self.assertEqual(truncate_context("Текст", 0), "")
        self.assertEqual(truncate_context(None, 10), "")
