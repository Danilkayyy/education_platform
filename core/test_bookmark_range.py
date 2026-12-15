from unittest.mock import patch

from django.test import TestCase

from .admin.forms import EquipmentAdminForm


class BookmarkRangeTests(TestCase):
    def test_bookmark_cannot_exceed_active_textbook(self):
        with patch('core.pdf_security.get_pdf_page_count', return_value=12):
            form = EquipmentAdminForm(data={'name': 'Pump', 'bookmark_name': 'pump', 'bookmark_page': 13})
            self.assertFalse(form.is_valid())
            self.assertIn('bookmark_page', form.errors)

    def test_last_page_is_valid(self):
        with patch('core.pdf_security.get_pdf_page_count', return_value=12):
            form = EquipmentAdminForm(data={'name': 'Pump', 'bookmark_name': 'pump', 'bookmark_page': 12})
            self.assertTrue(form.is_valid(), form.errors)
