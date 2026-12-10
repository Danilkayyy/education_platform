from unittest.mock import patch

from django.contrib import admin
from django.test import TestCase

from .admin.equipment import EquipmentAdmin
from .models import Equipment


class EquipmentAdminTests(TestCase):
    def setUp(self):
        self.model_admin = EquipmentAdmin(Equipment, admin.site)

    def test_activation_counts_objects_from_the_inactive_filter(self):
        equipment = Equipment.objects.create(name="Аппарат", is_active=False)
        selection = Equipment.objects.filter(pk=equipment.pk, is_active=False)

        with patch.object(self.model_admin, "message_user") as message:
            self.model_admin.make_active(None, selection)

        equipment.refresh_from_db()
        self.assertTrue(equipment.is_active)
        message.assert_called_once_with(None, "Активировано 1 оборудований")

    def test_deactivation_counts_objects_from_the_active_filter(self):
        equipment = Equipment.objects.create(name="Аппарат", is_active=True)
        selection = Equipment.objects.filter(pk=equipment.pk, is_active=True)

        with patch.object(self.model_admin, "message_user") as message:
            self.model_admin.make_inactive(None, selection)

        equipment.refresh_from_db()
        self.assertFalse(equipment.is_active)
        message.assert_called_once_with(None, "Деактивировано 1 оборудований")
