from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from .models import AIJob


class CleanupAIJobsTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="cleanup-test")

    def old_job(self, status, updated_at):
        job = AIJob.objects.create(user=self.user, status=status)
        AIJob.objects.filter(pk=job.pk).update(
            created_at=timezone.now() - timedelta(days=10), updated_at=updated_at,
        )
        return job

    @patch("core.management.commands.cleanup_ai_jobs.release_ai_slot")
    def test_expiry_preserves_recently_updated_running_jobs(self, release):
        running = self.old_job(AIJob.Status.RUNNING, timezone.now())
        finished = self.old_job(AIJob.Status.SUCCEEDED, timezone.now() - timedelta(days=10))
        call_command("cleanup_ai_jobs", stdout=StringIO())
        self.assertTrue(AIJob.objects.filter(pk=running.pk).exists())
        self.assertFalse(AIJob.objects.filter(pk=finished.pk).exists())
        release.assert_called_once_with(str(finished.pk))

    @patch("core.management.commands.cleanup_ai_jobs.release_ai_slot")
    def test_stale_running_job_is_failed_and_expired(self, release):
        job = self.old_job(AIJob.Status.RUNNING, timezone.now() - timedelta(hours=1))
        call_command("cleanup_ai_jobs", stdout=StringIO())
        job.refresh_from_db()
        self.assertEqual(job.status, AIJob.Status.FAILED)
        self.assertEqual(job.question, '')

    def test_invalid_limits_fail_the_command(self):
        with self.assertRaises(CommandError):
            call_command("cleanup_ai_jobs", retention_days=0, stdout=StringIO())
