from django.test import SimpleTestCase, TestCase

from .admin.forms import EquipmentAdminForm
from .models import Equipment
from .resource_urls import safe_resource_url


class ResourceUrlTests(SimpleTestCase):
    def test_allowed_urls(self):
        for value in ('/trainer/42/', 'https://example.org/a?x=1', 'http://example.org:8080/'):
            with self.subTest(value=value):
                self.assertEqual(safe_resource_url(value), value)

    def test_rejects_unsafe_urls(self):
        for value in ('javascript:alert(1)', '//evil.example', 'https://user:pass@example.org',
                      'https://example.org:bad', '/\\evil.example', '/a\nb', 'data:text/html,test'):
            with self.subTest(value=value):
                self.assertEqual(safe_resource_url(value), '')

    def test_existing_unsafe_links_are_hidden(self):
        equipment = Equipment(path_to_vr='javascript:alert(1)', path_to_trainer='/trainer/')
        self.assertEqual(equipment.safe_vr_url, '')
        self.assertEqual(equipment.safe_trainer_url, '/trainer/')


class EquipmentLinkFormTests(TestCase):
    def test_rejects_unsafe_link_in_admin(self):
        form = EquipmentAdminForm(data={'name': 'Аппарат', 'path_to_vr': 'javascript:alert(1)'})
        self.assertFalse(form.is_valid())
        self.assertIn('path_to_vr', form.errors)
