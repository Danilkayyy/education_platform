from django.test import TestCase
from django.urls import reverse

from .models import Equipment


class CatalogMultiValueFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.current = Equipment.objects.create(
            name="Современный аппарат", industries="oil_gas,food", phases="gas,liquid",
            sanitary_classes="class_ii", conditions="high_temp,vacuum",
            construction_features="stirrer,jacket",
        )
        cls.legacy = Equipment.objects.create(
            name="Старый аппарат", industry="oil_gas", phase="gas",
            sanitary_class="class_i", has_stirrer=True,
        )
        cls.other = Equipment.objects.create(
            name="Другой аппарат", industries="food", phases="solid",
            sanitary_classes="class_iii", conditions="high_temp",
            construction_features="coil",
        )

    def matching_ids(self, **filters):
        response = self.client.get(reverse("catalog"), filters)
        self.assertEqual(response.status_code, 200)
        return {item.pk for item in response.context["page_obj"]}

    def test_multi_value_and_legacy_fields_are_both_searched(self):
        self.assertEqual(self.matching_ids(industry="oil_gas", phase="gas"),
                         {self.current.pk, self.legacy.pk})

    def test_values_match_whole_tokens(self):
        self.assertEqual(self.matching_ids(sanitary_class="class_i"), {self.legacy.pk})

    def test_vacuum_uses_conditions_and_construction_uses_new_fields(self):
        self.assertEqual(self.matching_ids(vacuum="true", has_jacket="true"), {self.current.pk})
        self.assertEqual(self.matching_ids(has_stirrer="true"), {self.current.pk, self.legacy.pk})
        self.assertEqual(self.matching_ids(has_coil="false"),
                         {self.current.pk, self.legacy.pk, self.other.pk})

    def test_unknown_choices_do_not_broaden_results(self):
        self.assertEqual(self.matching_ids(phase="unknown"), set())

    def test_functional_type_must_be_a_known_choice(self):
        self.assertEqual(self.matching_ids(functional_type="invalid"), set())
