from django.test import TestCase
from django.urls import reverse

from .models import Equipment


class CatalogSearchTests(TestCase):
    def test_terms_can_appear_in_different_order_and_fields(self):
        item = Equipment.objects.create(name='Центробежный насос', short_description='Подача воды')
        Equipment.objects.create(name='Шестерённый насос', short_description='Подача воды')
        response = self.client.get(reverse('catalog'), {'q': 'насос центробежный воды'})
        self.assertEqual(list(response.context['page_obj'].object_list), [item])

    def test_every_term_is_required(self):
        Equipment.objects.create(name='Насос')
        response = self.client.get(reverse('catalog'), {'q': 'насос турбина'})
        self.assertEqual(response.context['page_obj'].paginator.count, 0)


    def test_repeated_search_terms_do_not_change_matching_equipment(self):
        item = Equipment.objects.create(name='Центробежный насос', short_description='Подача воды')
        for query in ('насос центробежный', 'насос насос центробежный'):
            with self.subTest(query=query):
                response = self.client.get(reverse('catalog'), {'q': query})
                self.assertEqual(list(response.context['page_obj'].object_list), [item])


    def test_search_treats_yo_and_e_as_equivalent(self):
        item = Equipment.objects.create(name='Шестерённый насос')
        response = self.client.get(reverse('catalog'), {'q': 'шестеренный насос'})
        self.assertIn(item, response.context['page_obj'].object_list)

    def test_search_finds_equipment_by_bookmark_name(self):
        equipment = Equipment.objects.create(name='Аппарат', bookmark_name='Циклонный сепаратор')
        response = self.client.get(reverse('catalog'), {'q': 'циклонный сепаратор'})
        self.assertIn(equipment, response.context['page_obj'].object_list)
