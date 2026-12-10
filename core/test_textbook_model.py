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
