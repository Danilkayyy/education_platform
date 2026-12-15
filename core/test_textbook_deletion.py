from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from .admin.textbook import TextbookAdmin
from .models import Textbook


class TextbookDeletionTests(TestCase):
    def setUp(self):
        self.model_admin = TextbookAdmin(Textbook, admin.site)
        self.request = RequestFactory().post('/admin/')
        self.request.user = get_user_model().objects.create_superuser('admin', password='test')

    def test_active_book_cannot_be_deleted_individually(self):
        book = Textbook(title='Активный', is_active=True)
        self.assertFalse(self.model_admin.has_delete_permission(self.request, book))
        book.is_active = False
        self.assertTrue(self.model_admin.has_delete_permission(self.request, book))

    def test_bulk_delete_marks_active_books_as_protected(self):
        book = Textbook.objects.create(title='Активный', is_active=False)
        Textbook.objects.filter(pk=book.pk).update(is_active=True)
        _, _, _, protected = self.model_admin.get_deleted_objects(Textbook.objects.all(), self.request)
        self.assertTrue(protected)
