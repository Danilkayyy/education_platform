from urllib.parse import parse_qs, urlsplit
from django.test import TestCase
from django.urls import reverse


class CatalogStateTests(TestCase):
    def test_selected_filters_and_sort_survive_rendering(self):
        response = self.client.get(reverse("catalog"), {
            "phase": ["gas", "liquid"], "industry": "oil_gas",
            "has_stirrer": "true", "sort": "-name", "q": "насос",
        })
        groups = {group["name"]: group for group in response.context["catalog_filter_groups"]}
        self.assertEqual(groups["phase"]["selected"], ["gas", "liquid"])
        self.assertEqual(groups["industry"]["selected"], ["oil_gas"])
        self.assertIn("has_stirrer", response.context["selected_flags"])
        self.assertEqual(response.context["catalog_sort"], "-name")
        self.assertContains(response, 'name="has_stirrer" value="true" checked')
        self.assertContains(response, 'type="hidden" name="phase" value="gas"')

    def test_sort_links_encode_values_preserve_repeated_filters_and_reset_page(self):
        response = self.client.get(reverse("catalog"), {"phase": ["gas", "liquid"], "q": "a&b", "page": 2})
        for option in response.context["catalog_sort_options"]:
            query = parse_qs(urlsplit(option["url"]).query)
            self.assertEqual(query["phase"], ["gas", "liquid"])
            self.assertEqual(query["q"], ["a&b"])
            self.assertNotIn("page", query)
