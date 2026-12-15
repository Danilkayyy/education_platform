"""Expire old AI job records and release reservations left by stale workers."""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import models
from django.utils import timezone

from core.ai_queue import release_ai_slot
from core.models import AIJob


class Command(BaseCommand):
    help = "Expire completed AI jobs and mark stale running jobs as failed."

    def add_arguments(self, parser):
        parser.add_argument('--retention-days', type=int, default=7)
        parser.add_argument('--stale-minutes', type=int, default=15)
        parser.add_argument('--queued-timeout-hours', type=int, default=6)
        parser.add_argument('--batch-size', type=int, default=500)

    def handle(self, *args, **options):
        retention_days = options['retention_days']
        stale_minutes = options['stale_minutes']
        queued_timeout_hours = options['queued_timeout_hours']
        batch_size = options['batch_size']
        if min(retention_days, stale_minutes, queued_timeout_hours, batch_size) <= 0:
            raise CommandError('All limits must be positive.')

        now = timezone.now()
        stale_cutoff = now - timedelta(minutes=stale_minutes)
        queued_cutoff = now - timedelta(hours=queued_timeout_hours)
        stale_ids = list(
            AIJob.objects.filter(
                models.Q(status=AIJob.Status.RUNNING, updated_at__lt=stale_cutoff)
                | models.Q(status=AIJob.Status.QUEUED, created_at__lt=queued_cutoff)
            ).order_by('updated_at').values_list('pk', flat=True)[:batch_size]
        )
        marked_failed = 0
        for job_id in stale_ids:
            changed = AIJob.objects.filter(
                models.Q(status=AIJob.Status.RUNNING, updated_at__lt=stale_cutoff)
                | models.Q(status=AIJob.Status.QUEUED, created_at__lt=queued_cutoff),
                pk=job_id,
            ).update(
                status=AIJob.Status.FAILED,
                question='',
                answer='Обработка прервалась. Отправьте вопрос ещё раз.',
                updated_at=now,
            )
            if changed:
                release_ai_slot(str(job_id))
                marked_failed += 1

        expiry_cutoff = now - timedelta(days=retention_days)
        terminal_statuses = (AIJob.Status.SUCCEEDED, AIJob.Status.FAILED)
        expired_ids = list(
            AIJob.objects.filter(created_at__lt=expiry_cutoff, status__in=terminal_statuses)
            .order_by('created_at').values_list('pk', flat=True)[:batch_size]
        )
        deleted_count = 0
        for job_id in expired_ids:
            # Recheck the state at deletion time so active work is never removed.
            deleted, _ = AIJob.objects.filter(
                pk=job_id, created_at__lt=expiry_cutoff, status__in=terminal_statuses,
            ).delete()
            if deleted:
                release_ai_slot(str(job_id))
                deleted_count += deleted

        self.stdout.write(
            f'Marked {marked_failed} stale AI jobs as failed; '
            f'deleted {deleted_count} expired records.'
        )
