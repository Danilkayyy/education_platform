from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class AiApiSessionTests(TestCase):
    def test_expired_session_returns_json_without_redirect(self):
        for url in (reverse('ai_status'), reverse('ai_job_status', args=[uuid4()])):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 401)
                self.assertIn('error', response.json())
                self.assertIn('no-store', response['Cache-Control'])

    def test_question_requires_authentication(self):
        response = self.client.post(reverse('ai_ask'), {'question': 'Вопрос'}, content_type='application/json')
        self.assertEqual(response.status_code, 401)
        self.assertIn('error', response.json())

    def test_unknown_job_returns_json(self):
        self.client.force_login(get_user_model().objects.create_user(username='api-session'))
        response = self.client.get(reverse('ai_job_status', args=[uuid4()]))
        self.assertEqual(response.status_code, 404)
        self.assertIn('error', response.json())
