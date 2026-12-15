from tempfile import TemporaryDirectory
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import News


class NewsAttachmentTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.settings = override_settings(MEDIA_ROOT=self.directory.name)
        self.settings.enable()
        self.addCleanup(self.settings.disable)
        self.news = News.objects.create(title='News', content='Text', is_published=False,
                                        attachment=SimpleUploadedFile('report.txt', b'content'))
        self.url = reverse('news_attachment', args=[self.news.pk])

    def test_draft_is_hidden_from_anonymous_readers(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_published_attachment_is_downloaded_as_a_file(self):
        self.news.is_published = True
        self.news.save(update_fields=['is_published'])
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(b''.join(response.streaming_content), b'content')
        response.close()

    def test_staff_with_permission_can_preview_a_draft(self):
        user = get_user_model().objects.create_superuser('admin', password='test-password')
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        response.close()

    def test_admin_form_uses_protected_preview_url(self):
        from .admin.forms import NewsAdminForm
        form = NewsAdminForm(instance=self.news)
        self.assertIn(self.url, str(form['attachment']))
        self.assertNotIn(self.news.attachment.url, str(form['attachment']))
