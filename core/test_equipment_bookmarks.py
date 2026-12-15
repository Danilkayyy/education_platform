from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import TestCase, override_settings
from pypdf import PdfReader, PdfWriter

from .models import Equipment


class EquipmentBookmarkTests(TestCase):
    def test_rebuild_preserves_outline_metadata_and_updates_existing_destination(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            textbook = root / "textbook" / "base.pdf"
            textbook.parent.mkdir()
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.add_blank_page(width=100, height=100)
            writer.add_outline_item("Глава", 0)
            writer.add_named_destination("equipment", 0)
            writer.add_named_destination("other", 0)
            writer.add_metadata({"/Title": "Учебник"})
            with textbook.open("wb") as stream:
                writer.write(stream)
            Equipment.objects.create(name="Насос", bookmark_name="equipment", bookmark_page=2)
            with override_settings(MEDIA_ROOT=str(root)):
                success, message = Equipment.rebuild_pdf_bookmarks()
                self.assertTrue(success, message)
                success, message = Equipment.rebuild_pdf_bookmarks()
                self.assertTrue(success, message)

            reader = PdfReader(textbook)
            self.assertEqual(len(reader.pages), 2)
            self.assertEqual(reader.outline[0].title, "Глава")
            self.assertEqual(reader.metadata.title, "Учебник")
            self.assertEqual(reader.get_destination_page_number(reader.named_destinations["equipment"]), 1)
            self.assertIn("other", reader.named_destinations)
