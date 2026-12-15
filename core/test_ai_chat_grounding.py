import asyncio
import unittest
from collections import OrderedDict
from unittest.mock import AsyncMock, patch

from langchain_core.documents import Document

from .ai_chat import AIChatService


class GroundedAnswerTests(unittest.TestCase):

    def test_navigation_does_not_override_substantive_questions(self):
        self.service.toc_entries = [
            {"chapter_number": "1", "section_number": None, "level": 1, "title": "Глава 1", "page": 5}
        ]
        self.assertIn("1 глав", self.service._handle_navigation_query("Сколько глав в учебнике?"))
        self.assertIsNone(self.service._handle_navigation_query("Сколько глав посвящено насосам?"))
        self.assertIsNone(self.service._handle_navigation_query("Покажи первую главу и объясни работу насоса"))

    def test_fallback_returns_relevant_summary_with_source(self):
        service = AIChatService.__new__(AIChatService)
        results = [
            {
                "chapter": "9", "section": "9.1", "subsection": None, "page": 841,
                "title": "Посторонний раздел",
                "text": "Режим работы установки задаётся производительностью аппарата.",
                "_rrf_score": 0.30,
            },
            {
                "chapter": "4", "section": "4.1", "subsection": None, "page": 254,
                "title": "Барабанные мельницы",
                "text": (
                    "Барабанная мельница представляет собой вращающийся "
                    "цилиндрический корпус, частично заполненный мелющими телами."
                ),
                "_rrf_score": 0.20,
            },
        ]

        answer = service._fallback_answer_from_results(
            results, "принцип работы барабанной мельницы"
        )

        self.assertIn("стр. 254", answer)
        self.assertNotIn("стр. 841", answer)
        self.assertIn("Барабанная мельница представляет собой", answer)

    def setUp(self):
        self.service = AIChatService.__new__(AIChatService)
        self.sources = [{"chapter": "7", "section": "7.3", "subsection": None, "page": 657}]
        self.citation = "глава 7, раздел 7.3, стр. 657"

    def test_fallback_skips_ocr_figure_captions_and_returns_clear_answer(self):
        results = [
            {
                "chapter": "4", "section": "4.1", "subsection": None, "page": 255,
                "title": "Барабанные шаровые мельницы",
                "text": (
                    "<255 Барабанные шаровые мельницы Схема процесса измельчения "
                    "материала в барабанной мельнице показана на рис."
                ),
                "_rrf_score": 0.30,
            },
            {
                "chapter": "4", "section": "4.1", "subsection": None, "page": 254,
                "title": "Барабанные мельницы",
                "text": (
                    "Барабанные мельницы относятся к машинам ударно-истирающего "
                    "действия и применяются для измельчения материалов."
                ),
                "_rrf_score": 0.20,
            },
        ]

        answer = self.service._fallback_answer_from_results(
            results, "барабанная мельница"
        )

        self.assertNotIn("В учебнике сказано:", answer)
        self.assertNotIn("стр. 255", answer)
        self.assertIn("стр. 254", answer)
        self.assertNotIn("Схема процесса", answer)

    def test_prompt_requests_natural_answers_and_ignores_ocr_captions(self):
        prompt = self.service._make_prompt(
            "принцип работы барабанной мельницы", "[1] fragment", []
        )

        self.assertIn("короткие шаги с новой строки", prompt)
        self.assertIn("подписи к рисункам", prompt)
        self.assertIn("поясняющий текст из других фрагментов", prompt)
        self.assertIn("Не цитируй фрагменты дословно", prompt)

    def test_rejects_citation_only_answers(self):
        for answer in ("Смотрите стр. 657.", "Источник [1].", "Глава 7, раздел 7.3, стр. 657."):
            with self.subTest(answer=answer):
                self.assertEqual(self.service._render_grounded_answer(answer, self.sources), "")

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
    async def test_qwen_request_timeout_returns_control_to_the_chat_view(self):
        async def slow_qwen(_prompt):
            await asyncio.sleep(3)
            return "late answer"

        service = AIChatService.__new__(AIChatService)
        with (
            patch("core.ai_chat.QWEN_API_TIMEOUT_SECONDS", 0.01),
            patch(
                "core.ai_chat.complete_chat",
                new_callable=AsyncMock,
                side_effect=slow_qwen,
            ) as complete,
        ):
            answer = await service._qwen_request("Вопрос")

        self.assertEqual(answer, "")
        complete.assert_awaited_once_with("Вопрос")

    async def test_missing_citation_gets_one_retry_with_the_existing_context(self):
        service = AIChatService.__new__(AIChatService)
        service.db = object()
        service.user_histories = OrderedDict()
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
            patch.object(service, "_qwen_request", new_callable=AsyncMock) as generate,
        ):
            generate.side_effect = [definition, f"{definition} [1]"]
            answer = await service.ask("demo", "что такое адсорбер")

        self.assertIn(definition, answer)
        self.assertIn("стр. 657", answer)
        self.assertEqual(generate.await_count, 2)
        search.assert_called_once_with("что такое адсорбер", k=10, timings=None)

    async def test_retry_shares_the_generation_deadline(self):
        service = AIChatService.__new__(AIChatService)
        service.db = object()
        service.user_histories = {}
        service.toc_entries = []
        source = {
            "page": 657, "chapter": "7", "section": "7.3", "subsection": None,
            "title": "Адсорберы", "text": "Адсорбер очищает газ.", "_rrf_score": 0.2,
        }

        async def generate(prompt):
            calls.append(prompt)
            if len(calls) == 1:
                await asyncio.sleep(0.02)
                return "Ответ без ссылки."
            await asyncio.sleep(2)
            return "Поздний ответ [1]."

        calls = []
        with (
            patch("core.ai_chat.QWEN_API_TIMEOUT_SECONDS", 0.05),
            patch.object(service, "_search", return_value=[source]),
            patch.object(service, "_qwen_request", side_effect=generate),
        ):
            answer = await service.ask("demo", "что такое адсорбер")

        self.assertIn("стр. 657", answer)
        self.assertNotIn("Поздний ответ", answer)
        self.assertEqual(len(calls), 2)

    async def test_empty_qwen_answer_falls_back_to_source_summary(self):
        service = AIChatService.__new__(AIChatService)
        service.db = object()
        service.user_histories = {}
        service.toc_entries = []
        source = {
            "page": 254, "chapter": "4", "section": "4.1", "subsection": None,
            "title": "Барабанные мельницы",
            "text": (
                "Барабанная мельница представляет собой вращающийся "
                "цилиндрический корпус, частично заполненный мелющими телами."
            ),
            "_rrf_score": 0.2,
            "_first_seen": 0,
        }
        with (
            patch.object(service, "_search", return_value=[source]),
            patch.object(
                service, "_qwen_request", new_callable=AsyncMock, return_value=""
            ),
        ):
            answer = await service.ask(
                "demo", "принцип работы барабанной мельницы"
            )

        self.assertIn("стр. 254", answer)
        self.assertIn("Барабанная мельница представляет собой", answer)

    async def test_definition_includes_the_start_of_the_retrieved_section(self):
        service = AIChatService.__new__(AIChatService)
        service.db = object()
        service.user_histories = {}
        service.toc_entries = [{"level": 3, "chapter_number": "7", "section_number": "7.3", "page": 648, "title": "7.3. Адсорбция"}]
        process_text = "Избирательное поглощение компонентов поверхностью твёрдого адсорбента."
        service._dense_documents = (service.db, None, {
            "previous": Document(page_content="7.2.3. Экстракторы", metadata={"page": 648}),
            "definition": Document(page_content=f"Вводный текст. 7.3. Адсорбция. {process_text}", metadata={"page": 648}),
        })
        result = {
            "page": 654, "chapter": "7", "section": "7.3", "subsection": None,
            "title": "Устройство адсорбера", "text": "Кольцевой адсорбер содержит корпус.",
            "_rrf_score": 0.25,
        }
        with (
            patch.object(service, "_search", return_value=[result]),
            patch.object(service, "_qwen_request", new_callable=AsyncMock) as generate,
        ):
            generate.return_value = "Адсорбер очищает среду на поверхности твёрдого адсорбента [1]."
            answer = await service.ask("demo", "что такое адсорбер")

        self.assertIn(process_text, generate.await_args.args[0])
        self.assertIn("стр. 648", answer)


class ConversationHistoryCacheTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.service = AIChatService.__new__(AIChatService)
        self.service.db = object()
        self.service.user_histories = OrderedDict()
        self.service.toc_entries = []
        self.source = {
            "page": 21,
            "chapter": "2",
            "section": "2.1",
            "subsection": None,
            "title": "Корпус аппарата",
            "text": "Корпус воспринимает нагрузку и удерживает рабочую среду.",
            "_rrf_score": 0.3,
            "_first_seen": 0,
        }

    async def test_history_is_lru_bounded_to_configured_user_count(self):
        with (
            patch("core.ai_chat.AI_HISTORY_MAX_USERS", 2),
            patch.object(self.service, "_search", return_value=[self.source]),
            patch.object(
                self.service,
                "_qwen_request",
                new_callable=AsyncMock,
                return_value="Корпус удерживает рабочую среду [1].",
            ),
        ):
            await self.service.ask("user-1", "Первый вопрос")
            await self.service.ask("user-2", "Второй вопрос")
            await self.service.ask("user-1", "Повторный вопрос")
            await self.service.ask("user-3", "Третий вопрос")

        self.assertEqual(list(self.service.user_histories), ["user-1", "user-3"])
        self.assertEqual(len(self.service.get_user_history("user-1")), 2)
        self.assertEqual(self.service.get_user_history("user-2"), [])

    async def test_unanswered_query_does_not_create_history_entry(self):
        with patch.object(self.service, "_search", return_value=[]):
            answer = await self.service.ask("user-with-no-result", "Неизвестный вопрос")

        self.assertIn("не найден", answer)
        self.assertEqual(self.service.user_histories, {})
