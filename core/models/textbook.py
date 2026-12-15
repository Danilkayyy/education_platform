import logging
import os
import shutil
import tempfile

from django.conf import settings
from django.db import connection, models, transaction
from pypdf import PdfReader

logger = logging.getLogger(__name__)

# Serialize active-book changes even when the table is initially empty.
_TEXTBOOK_ACTIVATION_LOCK = 0x4454424B


class Textbook(models.Model):
    """Модель для управления учебниками"""
    title = models.CharField(
        max_length=200,
        verbose_name="Название",
        help_text="Например: Учебник 2024, Версия 2.0 и т.д."
    )
    file = models.FileField(
        upload_to='textbook/versions/',
        verbose_name="PDF файл",
        help_text="Загрузите PDF учебника"
    )
    uploaded_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата загрузки"
    )
    is_active = models.BooleanField(
        default=False,
        verbose_name="Активен",
        help_text="Использовать этот файл как основной учебник"
    )
    description = models.TextField(
        verbose_name="Описание",
        blank=True,
        null=True,
        help_text="Информация о версии, изменениях"
    )
    page_count = models.IntegerField(
        verbose_name="Количество страниц",
        blank=True,
        null=True,
        editable=False
    )
    file_size = models.CharField(
        max_length=20,
        verbose_name="Размер файла",
        blank=True,
        null=True,
        editable=False
    )

    class Meta:
        verbose_name = "Учебник"
        verbose_name_plural = "Учебники"
        ordering = ['-is_active', '-uploaded_at']

    def __str__(self):
        active = " (активен)" if self.is_active else ""
        date = self.uploaded_at.strftime('%d.%m.%Y') if self.uploaded_at else 'без даты'
        return f"{self.title}{active} - {date}"

    @transaction.atomic
    def save(self, *args, **kwargs):
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_xact_lock(%s)', [_TEXTBOOK_ACTIVATION_LOCK])
        previous = None
        if self.pk:
            previous = Textbook.objects.filter(pk=self.pk).values('is_active', 'file').first()

        update_fields = kwargs.get('update_fields')
        file_is_saved = update_fields is None or 'file' in update_fields
        new_upload = bool(self.file and not getattr(self.file, '_committed', True))
        file_changed = bool(
            file_is_saved and self.file
            and (new_upload or previous is None or previous['file'] != self.file.name)
        )
        if file_changed and update_fields is not None:
            kwargs['update_fields'] = set(update_fields) | {'page_count', 'file_size'}
        active_is_saved = update_fields is None or 'is_active' in update_fields
        effective_active = self.is_active if active_is_saved or previous is None else previous['is_active']
        should_sync_pdf = bool(
            effective_active and (previous is None or not previous['is_active'] or file_changed)
        )

        # If this textbook becomes active, deactivate the other versions.
        if effective_active:
            Textbook.objects.filter(is_active=True).exclude(pk=self.pk).update(is_active=False)

        if self.file and file_changed:
            size_bytes = self.file.size
            if size_bytes < 1024 * 1024:
                self.file_size = f"{size_bytes / 1024:.1f} KB"
            else:
                self.file_size = f"{size_bytes / (1024 * 1024):.1f} MB"

            try:
                reader = PdfReader(self.file)
                self.page_count = len(reader.pages)
            except Exception:
                self.page_count = 0
            finally:
                if hasattr(self.file, 'seek'):
                    self.file.seek(0)

        super().save(*args, **kwargs)

        # Only copy when activating or replacing the active PDF, and replace it atomically.
        source_name = self.file.name if file_is_saved or previous is None else previous['file']
        if should_sync_pdf and source_name:
            base_path = os.path.join(settings.MEDIA_ROOT, 'textbook', 'base.pdf')
            base_directory = os.path.dirname(base_path)
            os.makedirs(base_directory, exist_ok=True)
            descriptor, temporary_path = tempfile.mkstemp(prefix='.base-', suffix='.pdf', dir=base_directory)
            os.close(descriptor)
            try:
                shutil.copy2(self.file.storage.path(source_name), temporary_path)
                os.replace(temporary_path, base_path)
            finally:
                if os.path.exists(temporary_path):
                    os.remove(temporary_path)

            def enqueue_textbook_prewarm():
                try:
                    from ..tasks import prewarm_textbook_cache

                    prewarm_textbook_cache.delay()
                except Exception:
                    logger.exception('Could not queue textbook cache prewarming')

            transaction.on_commit(enqueue_textbook_prewarm)

    def get_download_url(self):
        """Return the permission-checked admin download URL."""
        from django.urls import reverse

        return reverse('admin:textbook-download', args=[self.pk]) if self.pk and self.file else '#'

    def get_filename(self):
        """Возвращает имя файла"""
        return os.path.basename(self.file.name) if self.file else ''
