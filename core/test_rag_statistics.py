from django.test import SimpleTestCase

from .rag_statistics import paired_bootstrap_mean_delta


class PairedBootstrapTests(SimpleTestCase):
    def test_constant_pair_delta_has_collapsed_interval(self):
        result = paired_bootstrap_mean_delta([0, 0, 0], [0.2, 0.2, 0.2], samples=500)
        self.assertAlmostEqual(result["mean_delta"], 0.2)
        self.assertAlmostEqual(result["ci_low"], 0.2)
        self.assertAlmostEqual(result["ci_high"], 0.2)

    def test_resampling_is_reproducible_and_paired(self):
        baseline = [0, 1, 0, 1]
        candidate = [1, 1, 0, 1]
        first = paired_bootstrap_mean_delta(baseline, candidate, samples=1000, seed=7)
        second = paired_bootstrap_mean_delta(baseline, candidate, samples=1000, seed=7)
        self.assertEqual(first, second)
        self.assertAlmostEqual(first["mean_delta"], 0.25)
        self.assertLessEqual(first["ci_low"], first["mean_delta"])
        self.assertGreaterEqual(first["ci_high"], first["mean_delta"])

    def test_rejects_unpaired_or_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, "equal length"):
            paired_bootstrap_mean_delta([1], [])
        with self.assertRaisesRegex(ValueError, "positive integer"):
            paired_bootstrap_mean_delta([1], [1], samples=0)
        with self.assertRaisesRegex(ValueError, "finite numbers"):
            paired_bootstrap_mean_delta([float("nan")], [1])
        with self.assertRaisesRegex(ValueError, "Confidence"):
            paired_bootstrap_mean_delta([1], [1], confidence=1.0)


    def test_paired_quantile_interval_preserves_constant_shift(self):
        from .rag_statistics import paired_bootstrap_quantile_delta

        result = paired_bootstrap_quantile_delta(
            [1, 2, 3, 4], [101, 102, 103, 104], samples=500, seed=2
        )
        self.assertAlmostEqual(result["delta"], 100)
        self.assertAlmostEqual(result["ci_low"], 100)
        self.assertAlmostEqual(result["ci_high"], 100)

    def test_paired_quantile_interval_is_reproducible_and_validates_quantile(self):
        from .rag_statistics import paired_bootstrap_quantile_delta

        first = paired_bootstrap_quantile_delta(
            [1, 2, 3, 4], [2, 3, 4, 5], samples=500, seed=9
        )
        second = paired_bootstrap_quantile_delta(
            [1, 2, 3, 4], [2, 3, 4, 5], samples=500, seed=9
        )
        self.assertEqual(first, second)
        with self.assertRaisesRegex(ValueError, "Quantile"):
            paired_bootstrap_quantile_delta([1], [1], quantile=1)
