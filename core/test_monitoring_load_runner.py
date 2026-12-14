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
