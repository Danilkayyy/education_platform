from unittest import TestCase
from .monitoring_load_runner import _percentile_95


class LoadPercentileTests(TestCase):
    def test_empty_samples_are_unknown(self):
        self.assertIsNone(_percentile_95([]))

    def test_nearest_rank_for_small_and_exact_samples(self):
        self.assertEqual(_percentile_95([3.14]), 3.1)
        self.assertEqual(_percentile_95(list(range(1, 21))), 19)
        self.assertEqual(_percentile_95(list(range(1, 22))), 20)

    def test_all_samples_are_used_without_mutating_input(self):
        values = [999] * 100 + [1] * 1000
        self.assertEqual(_percentile_95(values), 999)
        self.assertEqual(values[0], 999)
