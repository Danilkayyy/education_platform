from django.test import TestCase

from .admin.forms import EquipmentAdminForm
from .models import Equipment


class EquipmentAdminFormTests(TestCase):
    def test_existing_multiple_selections_are_checked_when_editing(self):
        equipment = Equipment.objects.create(
            name="Адсорбер",
            industries="oil_gas,legacy-industry",
            materials="steel",
        )

        form = EquipmentAdminForm(instance=equipment)

        self.assertEqual(form.initial["industries"], ["oil_gas", "legacy-industry"])
        self.assertEqual(form.initial["materials"], ["steel"])
        self.assertIn(
            ("legacy-industry", "legacy-industry (сохранено ранее)"),
            form.fields["industries"].choices,
        )

    def test_existing_selection_is_saved_when_another_selection_is_added(self):
        equipment = Equipment.objects.create(
            name="Адсорбер",
            industries="oil_gas",
        )
        form_data = {
            "name": "Адсорбер",
            "industries": ["oil_gas", "chemical"],
        }
        form = EquipmentAdminForm(data=form_data, instance=equipment)

        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save()

        self.assertEqual(updated.industries, "oil_gas,chemical")
