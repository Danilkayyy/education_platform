from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase
from pypdf import PdfReader, PdfWriter

from .pdf_security import extract_page_pdf


class ParallelPdfTests(SimpleTestCase):
    def test_parallel_extraction_returns_the_requested_pages(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'book.pdf'
            writer = PdfWriter()
            for index in range(12):
                writer.add_blank_page(width=100 + index, height=200)
            with path.open('wb') as stream:
                writer.write(stream)
            numbers = list(range(1, 13)) * 3

            def width(page):
                content = extract_page_pdf(page, str(path))
                return int(PdfReader(BytesIO(content)).pages[0].mediabox.width)

            with ThreadPoolExecutor(max_workers=8) as pool:
                self.assertEqual(list(pool.map(width, numbers)), [99 + page for page in numbers])
