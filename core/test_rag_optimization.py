from django.test import SimpleTestCase

from .rag_optimization import SearchPoint, dominates, pareto_front, select_configuration


class ParetoTests(SimpleTestCase):
    def test_dominance_respects_quality_and_latency(self):
        better = SearchPoint(20, .85, .6, .7, 1000)
        worse = SearchPoint(30, .8, .5, .6, 1200)
        tradeoff = SearchPoint(50, .9, .7, .8, 2000)
        self.assertTrue(dominates(better, worse))
        self.assertFalse(dominates(better, tradeoff))
        self.assertEqual(pareto_front([worse, tradeoff, better]), [better, tradeoff])

    def test_strict_constraints_and_tie_breaks(self):
        boundary = SearchPoint(10, .8, .8, .8, 1000)
        slow = SearchPoint(20, .9, .8, .8, 4000)
        fast = SearchPoint(30, .85, .7, .7, 1500)
        self.assertIsNone(select_configuration([boundary, slow]))
        self.assertEqual(select_configuration([boundary, slow, fast]), fast)

    def test_invalid_measurements_are_rejected(self):
        for values in [(0, .8, .5, .5, 1), (10, float('nan'), .5, .5, 1),
                       (10, .8, .5, .5, float('inf'))]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                SearchPoint(*values)
