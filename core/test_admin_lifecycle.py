from unittest.mock import patch
from django.contrib import admin
from django.test import RequestFactory, TestCase

from .admin.equipment import EquipmentAdmin
from .admin.textbook import TextbookAdmin
from .models import Equipment, Textbook


class AdminLifecycleTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().post("/admin/")

    def test_deleting_bookmarked_equipment_refreshes_after_commit(self):
        equipment = Equipment.objects.create(name="Насос", bookmark_name="pump")
        model_admin = EquipmentAdmin(Equipment, admin.site)
        with patch.object(Equipment, "rebuild_pdf_bookmarks", return_value=(True, "ok")) as rebuild:
            with patch.object(model_admin, "message_user"):
                with self.captureOnCommitCallbacks(execute=True):
                    model_admin.delete_model(self.request, equipment)
                    rebuild.assert_not_called()
        rebuild.assert_called_once()

    def test_bulk_delete_without_bookmarks_does_not_rewrite_pdf(self):
        Equipment.objects.create(name="Насос")
        model_admin = EquipmentAdmin(Equipment, admin.site)
        with patch.object(Equipment, "rebuild_pdf_bookmarks") as rebuild:
            with self.captureOnCommitCallbacks(execute=True):
                model_admin.delete_queryset(self.request, Equipment.objects.all())
        rebuild.assert_not_called()

    def test_empty_textbook_action_reports_error(self):
        model_admin = TextbookAdmin(Textbook, admin.site)
        with patch.object(model_admin, "message_user") as message:
            model_admin.activate_selected(self.request, Textbook.objects.none())
        message.assert_called_once()

    def test_bookmark_edit_only_rebuilds_after_commit(self):
        equipment = Equipment.objects.create(name='Насос', bookmark_name='pump', bookmark_page=1)
        model_admin = EquipmentAdmin(Equipment, admin.site)
        from types import SimpleNamespace
        form = SimpleNamespace(changed_data=['bookmark_page'])
        with (
            patch.object(Equipment, 'add_bookmark_to_pdf', return_value=(True, 'ok')) as rebuild,
            patch.object(model_admin, 'message_user'),
            self.captureOnCommitCallbacks(execute=True),
        ):
            model_admin.save_model(self.request, equipment, form, True)
            rebuild.assert_not_called()
        rebuild.assert_called_once()
