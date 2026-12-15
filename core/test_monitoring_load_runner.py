from django.core.exceptions import DisallowedHost
from django.test import RequestFactory, SimpleTestCase, override_settings

from .monitoring import _monitoring_load_target


class MonitoringLoadTargetTests(SimpleTestCase):
    @override_settings(ALLOWED_HOSTS=["82.179.158.140"])
    def test_secure_request_uses_validated_host_for_tls(self):
        request = RequestFactory().post(
            "/", secure=True, HTTP_HOST="82.179.158.140"
        )

        self.assertEqual(
            _monitoring_load_target(request),
            ("82.179.158.140", "https://82.179.158.140"),
        )

    @override_settings(ALLOWED_HOSTS=["82.179.158.140"])
    def test_rejects_a_host_outside_django_allowed_hosts(self):
        request = RequestFactory().post(
            "/", secure=True, HTTP_HOST="attacker.example"
        )

        with self.assertRaises(DisallowedHost):
            _monitoring_load_target(request)

    @override_settings(ALLOWED_HOSTS=["82.179.158.140"])
    def test_rejects_insecure_request(self):
        request = RequestFactory().post(
            "/", secure=False, HTTP_HOST="82.179.158.140"
        )

        with self.assertRaises(ValueError):
            _monitoring_load_target(request)


class MonitoringStartFailureTests(SimpleTestCase):
    @override_settings(ALLOWED_HOSTS=["example.test"])
    def test_failed_state_publication_releases_reservation(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from redis.exceptions import ConnectionError
        from .monitoring import start_monitoring_load_test

        request = RequestFactory().post("/", secure=True, HTTP_HOST="example.test")
        request.user = SimpleNamespace(is_superuser=True)
        with (
            patch("core.monitoring.claim_active_run", return_value=True),
            patch("core.monitoring.cache.set", side_effect=ConnectionError()),
            patch("core.monitoring.release_active_run") as release,
            patch("core.monitoring.subprocess.Popen") as process,
        ):
            response = start_monitoring_load_test(request)
        self.assertEqual(response.status_code, 503)
        release.assert_called_once()
        process.assert_not_called()

    @override_settings(ALLOWED_HOSTS=["example.test"])
    def test_unavailable_state_during_conflict_returns_service_unavailable(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from redis.exceptions import ConnectionError
        from .monitoring import start_monitoring_load_test

        request = RequestFactory().post("/", secure=True, HTTP_HOST="example.test")
        request.user = SimpleNamespace(is_superuser=True)
        with (
            patch("core.monitoring.claim_active_run", return_value=False),
            patch("core.monitoring.get_load_test_state", side_effect=ConnectionError()),
        ):
            response = start_monitoring_load_test(request)
        self.assertEqual(response.status_code, 503)
