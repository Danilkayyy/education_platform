import os
import sys
import django

# Настраиваем Django перед импортом моделей и сервисов
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

# Теперь можно импортировать из Django-приложений
from django.test import TestCase
from .ai_chat import ai_chat_service

import asyncio
import time


class ParallelChatTest(TestCase):

    def test_parallel_requests(self):
        """Тест параллельных запросов"""

        questions = [
            "Что такое адсорбер?",
            "Что такое абсорбер?",
            "Что такое теплообменник?",
            "Что такое адсорбер?",
            "Что такое абсорбер?",
            "Что такое теплообменник?",
            "Что такое адсорбер?",
            "Что такое абсорбер?",
            "Что такое теплообменник?",
            "Что такое адсорбер?",

        ]

        async def make_request(user_id, question):
            start = time.time()
            answer = await ai_chat_service.ask(user_id, question)
            elapsed = time.time() - start
            return elapsed, answer[:100]

        async def run_parallel():
            tasks = [make_request(f"user_{i}", q) for i, q in enumerate(questions)]
            return await asyncio.gather(*tasks)

        print("\n" + "=" * 60)
        print("ТЕСТ ПАРАЛЛЕЛЬНЫХ ЗАПРОСОВ")
        print("=" * 60)

        start_all = time.time()
        results = asyncio.run(run_parallel())
        total_time = time.time() - start_all

        for i, (elapsed, answer) in enumerate(results):
            print(f"[user_{i + 1}] {elapsed:.2f} сек -> {answer}...")

        avg_time = sum(r[0] for r in results) / len(results)

        print(f"\nОбщее время {len(questions)} запросов: {total_time:.2f} сек")
        print(f"Среднее время на запрос: {avg_time:.2f} сек")

        if total_time < avg_time * 2.5:
            print("\n✅ ПАРАЛЛЕЛЬНАЯ ОБРАБОТКА РАБОТАЕТ!")
        else:
            print("\n⚠️ ЗАПРОСЫ ВЫПОЛНЯЮТСЯ ПОСЛЕДОВАТЕЛЬНО!")