from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


@override_settings(
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}},
    AUTH_REGISTRATION_MAX_ATTEMPTS=1,
)
class RegistrationLimitTests(TestCase):
    def test_limit_applies_to_post_from_same_address(self):
        data = {'username': 'new-reader', 'password1': 'SafeFixturePass!421', 'password2': 'SafeFixturePass!421'}
        self.assertEqual(self.client.post(reverse('register'), data).status_code, 302)
        self.assertEqual(self.client.post(reverse('register'), data).status_code, 429)
        self.assertEqual(get_user_model().objects.filter(username='new-reader').count(), 1)

    def test_cache_failure_does_not_create_an_unlimited_registration(self):
        with patch('core.views.cache.add', side_effect=ConnectionError()):
            response = self.client.post(reverse('register'), {'username': 'reader'})
        self.assertEqual(response.status_code, 503)
        self.assertFalse(get_user_model().objects.filter(username='reader').exists())
