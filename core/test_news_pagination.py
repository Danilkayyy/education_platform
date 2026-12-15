from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import News


class NewsPaginationTests(TestCase):
    def test_equal_publication_dates_have_stable_page_boundaries(self):
        date = timezone.now()
        items = News.objects.bulk_create([
            News(title=f'Новость {i}', content='Текст', created_at=date) for i in range(8)
        ])
        first = self.client.get(reverse('news_list')).context['page_obj']
        second = self.client.get(reverse('news_list'), {'page': 2}).context['page_obj']
        self.assertEqual([item.pk for item in first] + [item.pk for item in second],
                         [item.pk for item in reversed(items)])

    def test_unpublished_news_is_excluded(self):
        News.objects.create(title='Черновик', content='Текст', is_published=False)
        response = self.client.get(reverse('news_list'))
        self.assertEqual(response.context['page_obj'].paginator.count, 0)
