import unittest

from .rag_navigation import requested_page_number, requested_toc_reference


class PageNavigationTests(unittest.TestCase):
    def test_explicit_and_bare_page_numbers_are_recognized(self):
        for command in ("Открой страницу 57", "страница № 57", "перейди к стр. 57", "открой 57", "57"):
            with self.subTest(command=command):
                self.assertEqual(requested_page_number(command), 57)

    def test_colloquial_complete_page_commands_are_recognized(self):
        for command in ("Перейди на страницу 57", "на странице № 57", "57 страница",
                        "Открой 57 страницу", "перейди на 57 страницу"):
            with self.subTest(command=command):
                self.assertEqual(requested_page_number(command), 57)

    def test_only_complete_page_commands_use_direct_navigation(self):
        for question in ("Покажи раздел 1.2", "Расскажи о насосе на странице 57", "На странице 57 объясни формулу", "Сколько глав в учебнике?"):
            with self.subTest(question=question):
                self.assertIsNone(requested_page_number(question))


class TocNavigationTests(unittest.TestCase):
    def test_explicit_and_standalone_references(self):
        for question in ("Открой раздел 4.1", "Где находится § 4.1", "4.1"):
            with self.subTest(question=question):
                self.assertEqual(requested_toc_reference(question), ("section", "4.1"))
        self.assertEqual(requested_toc_reference("Покажи главу 7"), ("chapter", "7"))

    def test_technical_questions_are_not_navigation(self):
        for question in ("Какое давление 4.1 МПа?", "Объясни формулу 4.1",
                         "Что описано в разделе 4.1 и как работает насос?"):
            with self.subTest(question=question):
                self.assertIsNone(requested_toc_reference(question))
