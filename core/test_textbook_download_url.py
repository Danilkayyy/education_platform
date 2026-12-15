from django.test import SimpleTestCase
from django.urls import reverse

from .models import Textbook


class TextbookDownloadUrlTests(SimpleTestCase):
    def test_saved_book_uses_protected_admin_route(self):
        book = Textbook(pk=7, file='textbook/versions/book.pdf')
        self.assertEqual(book.get_download_url(), reverse('admin:textbook-download', args=[7]))

    def test_unsaved_book_has_no_download_url(self):
        self.assertEqual(Textbook(file='book.pdf').get_download_url(), '#')
