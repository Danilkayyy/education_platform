from unittest.mock import patch

from django.test import SimpleTestCase

from .monitoring import _instant_query, _range_query


class PrometheusMetricTests(SimpleTestCase):
    def test_instant_nonfinite_or_malformed_values_are_json_safe(self):
        for value in (["1", "NaN"], ["1", "+Inf"], ["1"], ["1", None]):
            with self.subTest(value=value), patch(
                "core.monitoring._prometheus_request", return_value=[{"value": value}]
            ):
                self.assertEqual(_instant_query("cpu", "query"), ("cpu", None))

    def test_instant_finite_value_is_preserved(self):
        with patch("core.monitoring._prometheus_request", return_value=[{"value": [1, "12.5"]}]):
            self.assertEqual(_instant_query("cpu", "query"), ("cpu", 12.5))

    def test_range_skips_invalid_timestamps_and_nonfinite_values(self):
        values = [["bad", "1"], [1, "NaN"], ["Inf", "2"], [2, "3.25"]]
        with patch("core.monitoring._prometheus_request", return_value=[{"values": values}]):
            self.assertEqual(_range_query("cpu", "query", 10),
                             ("cpu", [{"time": 2000, "value": 3.25}]))


class MonitoringDegradedModeTests(SimpleTestCase):
    def test_unavailable_dependencies_do_not_break_dashboard(self):
        from django.db import DatabaseError
        from redis.exceptions import ConnectionError
        from .monitoring import _load_live_metrics

        with (
            patch("core.monitoring._instant_query", side_effect=lambda name, query: (name, None)),
            patch("core.monitoring.cache.get_or_set", side_effect=ConnectionError()),
            patch("core.monitoring.AIJob.objects.values", side_effect=DatabaseError()),
            patch("core.monitoring.get_load_test_state", side_effect=ConnectionError()),
        ):
            metrics = _load_live_metrics()
        self.assertTrue(metrics["monitoring_error"])
        self.assertFalse(metrics["alerts_available"])
        self.assertIsNone(metrics["queued_ai_jobs"])
        self.assertIsNone(metrics["running_ai_jobs"])
        self.assertIsNone(metrics["load_test"])
