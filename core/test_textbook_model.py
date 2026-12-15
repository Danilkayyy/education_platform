from unittest.mock import patch

from django.db import models
from django.test import TestCase

from .models import Textbook


class TextbookSaveTests(TestCase):
    def test_failed_activation_keeps_the_previous_textbook_active(self):
        active = Textbook.objects.create(title="Current", file="", is_active=True)
        candidate = Textbook.objects.create(title="Candidate", file="", is_active=False)
        candidate.is_active = True

        with patch.object(models.Model, "save", side_effect=RuntimeError("save failed")):
            with self.assertRaises(RuntimeError):
                candidate.save()

        active.refresh_from_db()
        candidate.refresh_from_db()
        self.assertTrue(active.is_active)
        self.assertFalse(candidate.is_active)

    def test_activation_queues_prewarming_after_commit(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.test import override_settings
        from pypdf import PdfWriter

        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            source = Path(directory) / "textbook" / "versions" / "test.pdf"
            source.parent.mkdir(parents=True)
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            with source.open("wb") as stream:
                writer.write(stream)
            with patch("core.tasks.prewarm_textbook_cache.delay") as enqueue:
                with self.captureOnCommitCallbacks(execute=True):
                    Textbook.objects.create(title="Учебник", file="textbook/versions/test.pdf", is_active=True)
                    enqueue.assert_not_called()
                enqueue.assert_called_once_with()
            self.assertTrue((Path(directory) / "textbook" / "base.pdf").is_file())

    def test_unsaved_textbook_has_a_safe_label(self):
        self.assertIn("Учебник", str(Textbook(title="Учебник")))

    def test_replacing_same_named_file_updates_active_copy_and_metadata(self):
        from io import BytesIO
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from pypdf import PdfReader, PdfWriter

        def pdf_bytes(pages):
            buffer = BytesIO()
            writer = PdfWriter()
            for _ in range(pages):
                writer.add_blank_page(width=100, height=100)
            writer.write(buffer)
            return buffer.getvalue()

        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            source = Path(directory) / "textbook" / "versions" / "same.pdf"
            source.parent.mkdir(parents=True)
            source.write_bytes(pdf_bytes(1))
            book = Textbook.objects.create(title="Учебник", file="textbook/versions/same.pdf", is_active=True)
            book.file = SimpleUploadedFile("same.pdf", pdf_bytes(2), content_type="application/pdf")
            with patch("core.tasks.prewarm_textbook_cache.delay"):
                book.save(update_fields={"file"})
            book.refresh_from_db()
            self.assertEqual(book.page_count, 2)
            self.assertEqual(len(PdfReader(Path(directory) / "textbook" / "base.pdf").pages), 2)

    def test_partial_save_does_not_activate_an_unsaved_flag(self):
        active = Textbook.objects.create(title="Первый", file="", is_active=True)
        other = Textbook.objects.create(title="Второй", file="", is_active=False)
        other.is_active = True
        other.title = "Изменённый"
        other.save(update_fields={"title"})
        active.refresh_from_db()
        other.refresh_from_db()
        self.assertTrue(active.is_active)
        self.assertFalse(other.is_active)
