import unittest
from unittest.mock import AsyncMock, patch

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

class AnswerRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_citation_gets_one_retry_with_the_existing_context(self):
        service = AIChatService.__new__(AIChatService)
        service.db = object()
        service.user_histories = {}
        service.toc_entries = []
        source = {
            "page": 657,
            "chapter": "7",
            "section": "7.3",
            "subsection": None,
            "title": "Адсорберы непрерывного действия",
            "text": "В адсорберах очищают газовую смесь при контакте с адсорбентом.",
        }
        definition = "Адсорбер — аппарат для очистки газовой смеси с помощью адсорбента."
        with (
            patch.object(service, "_search", return_value=[source]) as search,
            patch.object(service, "_gigachat_request", new_callable=AsyncMock) as generate,
        ):
            generate.side_effect = [definition, f"{definition} [1]"]
            answer = await service.ask("demo", "что такое адсорбер")

        self.assertIn(definition, answer)
        self.assertIn("стр. 657", answer)
        self.assertEqual(generate.await_count, 2)
        search.assert_called_once_with("что такое адсорбер", k=10)
