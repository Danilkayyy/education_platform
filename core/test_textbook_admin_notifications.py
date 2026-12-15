from types import SimpleNamespace
from unittest.mock import patch

from django.contrib import admin
from django.test import SimpleTestCase

from .admin.textbook import TextbookAdmin
from .models import Textbook


class TextbookAdminNotificationTests(SimpleTestCase):
    def test_title_edit_does_not_report_reactivation(self):
        model_admin = TextbookAdmin(Textbook, admin.site)
        with patch.object(admin.ModelAdmin, 'save_model'), patch.object(model_admin, 'message_user') as message:
            model_admin.save_model(None, SimpleNamespace(is_active=True),
                                   SimpleNamespace(changed_data=['title']), True)
        message.assert_not_called()

    def test_active_file_change_warns_about_index(self):
        model_admin = TextbookAdmin(Textbook, admin.site)
        with patch.object(admin.ModelAdmin, 'save_model'), patch.object(model_admin, 'message_user') as message:
            model_admin.save_model(None, SimpleNamespace(is_active=True, title='Book'),
                                   SimpleNamespace(changed_data=['file']), True)
        self.assertEqual(message.call_count, 2)
