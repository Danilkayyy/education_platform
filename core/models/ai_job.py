import uuid

from django.conf import settings
from django.db import models


class AIJob(models.Model):
    """Short-lived, user-owned AI request state shared with the worker."""

    class Status(models.TextChoices):
        QUEUED = 'queued', 'В очереди'
        RUNNING = 'running', 'Выполняется'
        SUCCEEDED = 'succeeded', 'Готово'
        FAILED = 'failed', 'Ошибка'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='ai_jobs')
    question = models.TextField(max_length=2000, blank=True)
    request_key = models.UUIDField(null=True, blank=True)
    request_fingerprint = models.CharField(max_length=64, blank=True, default='')
    answer = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', '-created_at'], name='core_aijob_user_created')]
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'request_key'],
                name='core_aijob_user_request_key',
            ),
        ]
