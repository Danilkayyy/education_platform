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

    def test_rebuild_removes_renamed_and_deleted_catalogue_destinations(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            textbook = root / "textbook" / "base.pdf"
            textbook.parent.mkdir()
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.add_blank_page(width=100, height=100)
            writer.add_named_destination("publisher", 0)
            with textbook.open("wb") as stream:
                writer.write(stream)
            equipment = Equipment.objects.create(name="Насос", bookmark_name="old", bookmark_page=1)
            with override_settings(MEDIA_ROOT=str(root)):
                self.assertTrue(Equipment.rebuild_pdf_bookmarks()[0])
                equipment.bookmark_name = "new"
                equipment.save(update_fields=["bookmark_name"])
                self.assertTrue(Equipment.rebuild_pdf_bookmarks()[0])
                names = PdfReader(textbook).named_destinations
                self.assertNotIn("old", names)
                self.assertIn("new", names)
                self.assertIn("publisher", names)
                equipment.delete()
                self.assertTrue(Equipment.rebuild_pdf_bookmarks()[0])
            names = PdfReader(textbook).named_destinations
            self.assertNotIn("new", names)
            self.assertIn("publisher", names)

    def test_invalid_duplicate_does_not_hide_a_valid_destination(self):
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            textbook = root / "textbook" / "base.pdf"
            textbook.parent.mkdir()
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.add_blank_page(width=100, height=100)
            with textbook.open("wb") as stream:
                writer.write(stream)
            Equipment.objects.create(name="Ошибка", bookmark_name="pump", bookmark_page=99)
            Equipment.objects.create(name="Насос", bookmark_name="pump", bookmark_page=2)
            with override_settings(MEDIA_ROOT=str(root)):
                success, message = Equipment.rebuild_pdf_bookmarks()
                self.assertTrue(success, message)
            reader = PdfReader(textbook)
            self.assertEqual(reader.get_destination_page_number(reader.named_destinations["pump"]), 1)
