import unittest

from .ai_chat import AIChatService


class GroundedAnswerTests(unittest.TestCase):
    def setUp(self):
        self.service = AIChatService.__new__(AIChatService)
        self.sources = [{"chapter": "7", "section": "7.3", "subsection": None, "page": 657}]
        self.citation = "глава 7, раздел 7.3, стр. 657"

    def test_explicit_citation_to_supplied_page_keeps_the_answer(self):
        answer = "Адсорбер очищает газовую смесь при контакте с адсорбентом (стр. 657)."
        rendered = self.service._render_grounded_answer(answer, self.sources)
        self.assertIn("Адсорбер очищает газовую смесь", rendered)
        self.assertIn(self.citation, rendered)

    def test_reference_to_prompt_fragment_is_still_supported(self):
        rendered = self.service._render_grounded_answer("Аппарат служит для очистки газа [1].", self.sources)
        self.assertIn(self.citation, rendered)

    def test_rejects_pages_and_reference_numbers_outside_the_context(self):
        for answer in (
            "Определение приведено на стр. 658.",
            "Определение приведено на стр. 657–659.",
            "Определение приведено на стр. 657, 659.",
            "Определение приведено на стр. 658 [1].",
            "Определение приведено здесь [2].",
        ):
            with self.subTest(answer=answer):
                self.assertEqual(self.service._render_grounded_answer(answer, self.sources), "")
