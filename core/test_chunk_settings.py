from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from .textbook_embeddings import _chunk_paragraphs, build_textbook_embeddings


class ChunkSettingsTests(SimpleTestCase):
    def test_invalid_settings_are_rejected_before_parsing(self):
        for size, overlap in ((0, 0), (-1, 0), (100, -1), (100, 100), (100, 101)):
            with self.subTest(size=size, overlap=overlap), patch(
                "core.textbook_embeddings.parse_pdf"
            ) as parse:
                with self.assertRaises(ValueError):
                    build_textbook_embeddings(chunk_size=size, chunk_overlap=overlap)
                parse.assert_not_called()

    def test_valid_boundary_settings(self):
        self.assertEqual(_chunk_paragraphs(["abc"], 3, 0), ["abc"])
        self.assertEqual(_chunk_paragraphs(["abcd"], 3, 2), ["abc", "bcd"])

    def test_command_reports_invalid_settings(self):
        with patch("core.management.commands.rebuild_textbook_embeddings.build_textbook_embeddings") as build:
            with self.assertRaises(CommandError):
                call_command("rebuild_textbook_embeddings", chunk_size=10, chunk_overlap=10)
        build.assert_not_called()
