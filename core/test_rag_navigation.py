import unittest

from .rag_navigation import requested_page_number


class PageNavigationTests(unittest.TestCase):
    def test_explicit_and_bare_page_numbers_are_recognized(self):
        for command in ("Открой страницу 57", "страница № 57", "перейди к стр. 57", "открой 57", "57"):
            with self.subTest(command=command):
                self.assertEqual(requested_page_number(command), 57)

    def test_only_complete_page_commands_use_direct_navigation(self):
        for question in ("Покажи раздел 1.2", "Расскажи о насосе на странице 57", "Сколько глав в учебнике?"):
            with self.subTest(question=question):
                self.assertIsNone(requested_page_number(question))
