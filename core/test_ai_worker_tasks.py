from datetime import timedelta
from io import StringIO
from unittest.mock import AsyncMock, Mock, patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from .models import AIJob
from .tasks import run_ai_job


class AiWorkerTaskTests(TestCase):
    def test_cleanup_allows_worker_to_finish_a_job_that_waited_in_queue(self):
        reader = get_user_model().objects.create_user(username="reader")
        job = AIJob.objects.create(user=reader, question="Что такое адсорбер?")
        queued_at = timezone.now() - timedelta(minutes=20)
        AIJob.objects.filter(pk=job.pk).update(created_at=queued_at, updated_at=queued_at)

        assistant = Mock(ask=AsyncMock(return_value="Адсорбер задерживает вещества на поверхности адсорбента."))

        def cleanup_and_get_service():
            call_command("cleanup_ai_jobs", stdout=StringIO())
            return assistant

        with (
            patch("core.tasks.get_ai_chat_service", side_effect=cleanup_and_get_service),
            patch("core.tasks.release_ai_slot"),
            patch("core.management.commands.cleanup_ai_jobs.release_ai_slot"),
        ):
            run_ai_job.run(str(job.pk))

        job.refresh_from_db()
        self.assertEqual(job.status, AIJob.Status.SUCCEEDED)
        self.assertIn("Адсорбер", job.answer)
