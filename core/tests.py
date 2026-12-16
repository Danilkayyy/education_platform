from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import AIJob


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    SESSION_ENGINE="django.contrib.sessions.backends.db",
    REDIS_URL="redis://unused.invalid/0",
)
class TextbookAssistantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reader = get_user_model().objects.create_user(username="reader")
        cls.other_reader = get_user_model().objects.create_user(username="other-reader")

    def setUp(self):
        cache.clear()
        self.client.force_login(self.reader)

    def test_direct_page_navigation_does_not_create_a_job(self):
        with patch("core.views.get_pdf_page_count", return_value=948):
            response = self.client.post(
                reverse("ai_ask"), {"question": "Перейди на страницу 57"}, content_type="application/json"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"answer": "Открываю страницу 57."})
        self.assertFalse(AIJob.objects.exists())

    def test_full_queue_does_not_leave_an_unprocessed_job(self):
        with patch("core.views.reserve_ai_slot", return_value=False):
            response = self.client.post(
                reverse("ai_ask"), {"question": "Что такое адсорбер?"}, content_type="application/json"
            )

        self.assertEqual(response.status_code, 429)
        self.assertFalse(AIJob.objects.exists())

    def test_successful_request_dispatches_a_job_for_the_reader(self):
        with (
            patch("core.views.reserve_ai_slot", return_value=True) as reserve,
            patch("core.views.run_ai_job.delay") as dispatch,
        ):
            response = self.client.post(
                reverse("ai_ask"), {"question": "Что такое адсорбер?"}, content_type="application/json"
            )

        self.assertEqual(response.status_code, 202)
        job = AIJob.objects.get(pk=response.json()["job_id"])
        self.assertEqual(job.user, self.reader)
        self.assertEqual(job.status, AIJob.Status.QUEUED)
        reserve.assert_called_once_with(str(job.pk), user_id=self.reader.pk)
        dispatch.assert_called_once_with(str(job.pk))

    def test_retry_reuses_the_existing_job_for_the_same_request_key(self):
        request_key = "a0cf63f5-865e-49de-b51e-672da69ea3fc"
        with (
            patch("core.views.reserve_ai_slot", return_value=True) as reserve,
            patch("core.views.run_ai_job.delay") as dispatch,
        ):
            first = self.client.post(
                reverse("ai_ask"),
                {"question": "Что такое адсорбер?"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=request_key,
            )
            retry = self.client.post(
                reverse("ai_ask"),
                {"question": "Что такое адсорбер?"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=request_key,
            )

        self.assertEqual(first.status_code, 202)
        self.assertEqual(retry.status_code, 202)
        self.assertEqual(first.json()["job_id"], retry.json()["job_id"])
        self.assertEqual(AIJob.objects.count(), 1)
        reserve.assert_called_once()
        dispatch.assert_called_once()

    def test_request_key_cannot_be_reused_for_another_question(self):
        request_key = "e7db42f3-0c1a-4f3d-af8f-2614eeae1832"
        with (
            patch("core.views.reserve_ai_slot", return_value=True) as reserve,
            patch("core.views.run_ai_job.delay") as dispatch,
        ):
            first = self.client.post(
                reverse("ai_ask"),
                {"question": "Что такое адсорбер?"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=request_key,
            )
            conflict = self.client.post(
                reverse("ai_ask"),
                {"question": "Что такое насос?"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=request_key,
            )

        self.assertEqual(first.status_code, 202)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(AIJob.objects.count(), 1)
        reserve.assert_called_once()
        dispatch.assert_called_once()

    def test_invalid_request_key_is_rejected(self):
        response = self.client.post(
            reverse("ai_ask"),
            {"question": "Что такое адсорбер?"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="invalid",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(AIJob.objects.exists())

    def test_broker_failure_releases_the_slot_and_marks_the_job_failed(self):
        with (
            patch("core.views.reserve_ai_slot", return_value=True),
            patch("core.views.release_ai_slot") as release,
            patch("core.views.run_ai_job.delay", side_effect=RuntimeError("broker unavailable")),
        ):
            response = self.client.post(
                reverse("ai_ask"), {"question": "Что такое адсорбер?"}, content_type="application/json"
            )

        self.assertEqual(response.status_code, 503)
        job = AIJob.objects.get()
        self.assertEqual(job.status, AIJob.Status.FAILED)
        self.assertEqual(job.question, "")
        release.assert_called_once_with(str(job.pk))

    def test_another_reader_cannot_open_an_ai_job(self):
        job = AIJob.objects.create(user=self.other_reader, question="Что такое адсорбер?")

        response = self.client.get(reverse("ai_job_status", kwargs={"job_id": job.pk}))

        self.assertEqual(response.status_code, 404)

    def test_ai_post_requires_csrf_even_for_an_authenticated_reader(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.reader)

        response = client.post(
            reverse("ai_ask"), {"question": "Открой страницу 57"}, content_type="application/json"
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(AIJob.objects.exists())
