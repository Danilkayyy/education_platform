import os
from unittest.mock import patch

from django.test import SimpleTestCase

from .ai_chat import _read_search_int, _read_search_weight


class SearchProfileEnvironmentTests(SimpleTestCase):
    def test_integer_settings_are_bounded_and_invalid_values_use_default(self):
        cases = (("8", 10), ("500", 200), ("75", 75))
        for value, expected in cases:
            with self.subTest(value=value), patch.dict(os.environ, {"RAG_TEST_INT": value}):
                self.assertEqual(_read_search_int("RAG_TEST_INT", 50, 10, 200), expected)
        with patch.dict(os.environ, {"RAG_TEST_INT": "invalid"}):
            self.assertEqual(_read_search_int("RAG_TEST_INT", 50, 10, 200), 50)

    def test_weight_settings_reject_nonfinite_and_bound_extremes(self):
        cases = (("-1", 0.0), ("3", 2.0), ("1.25", 1.25))
        for value, expected in cases:
            with self.subTest(value=value), patch.dict(os.environ, {"RAG_TEST_WEIGHT": value}):
                self.assertEqual(_read_search_weight("RAG_TEST_WEIGHT", 0.75, 0.0, 2.0), expected)
        for value in ("invalid", "nan", "inf"):
            with self.subTest(value=value), patch.dict(os.environ, {"RAG_TEST_WEIGHT": value}):
                self.assertEqual(_read_search_weight("RAG_TEST_WEIGHT", 0.75, 0.0, 2.0), 0.75)
