from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from pypdf import PdfWriter

from .admin.forms import TextbookAdminForm


class TextbookUploadTests(TestCase):
    def test_invalid_pdf_with_valid_header_is_rejected(self):
        file = SimpleUploadedFile('broken.pdf', b'%PDF-1.7\ninvalid')
        form = TextbookAdminForm(data={'title': 'Учебник'}, files={'file': file})
        self.assertFalse(form.is_valid())
        self.assertIn('file', form.errors)

    def test_valid_pdf_is_accepted_and_rewound(self):
        buffer = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.write(buffer)
        file = SimpleUploadedFile('book.pdf', buffer.getvalue())
        form = TextbookAdminForm(data={'title': 'Учебник'}, files={'file': file})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(file.tell(), 0)
