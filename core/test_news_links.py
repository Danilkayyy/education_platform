from django.test import SimpleTestCase, TestCase

from .admin.forms import NewsAdminForm
from .models import News


class NewsLinkTests(SimpleTestCase):
    def test_existing_unsafe_link_is_hidden(self):
        self.assertEqual(News(external_link='javascript:alert(1)').safe_external_url, '')
        self.assertEqual(News(external_link='https://example.org/news').safe_external_url, 'https://example.org/news')


class NewsLinkFormTests(TestCase):
    def test_non_http_links_are_rejected(self):
        form = NewsAdminForm(data={'title': 'Новость', 'content': 'Текст', 'external_link': 'ftp://example.org/file'})
        self.assertFalse(form.is_valid())
        self.assertIn('external_link', form.errors)
