from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .models import Equipment
from .views import _validated_choice_values


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}})
class CatalogTests(TestCase):
    def test_catalog_page_only_counts_and_fetches_the_matching_equipment(self):
        Equipment.objects.bulk_create([
            Equipment(name="Аппарат А", industry="oil_gas"),
            Equipment(name="Аппарат Б", industry="oil_gas", is_active=False),
            Equipment(name="Аппарат В", industry="food"),
        ])
        with self.assertNumQueries(2):
            response = self.client.get(reverse("catalog"), {"industry": "oil_gas"})

        self.assertContains(response, "Аппарат А")
        self.assertNotContains(response, "Аппарат Б")
        self.assertNotContains(response, "Аппарат В")


class CatalogFilterValueTests(SimpleTestCase):
    def test_multi_select_values_are_whitelisted_and_deduplicated(self):
        values = ['thermal'] * 1200 + ['unsupported']

        self.assertEqual(
            _validated_choice_values(values, Equipment.PROCESS_LEVEL1_CHOICES),
            ['thermal'],
        )
        self.assertEqual(
            _validated_choice_values(['unsupported'], Equipment.PHASE_CHOICES),
            [],
        )
