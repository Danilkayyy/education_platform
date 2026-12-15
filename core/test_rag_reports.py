from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase

from .rag_reports import write_report


class ReportWriteTests(SimpleTestCase):
    def test_failed_publication_preserves_previous_report(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'report.json'
            path.write_text('previous', encoding='utf-8')
            with patch('core.rag_reports.os.replace', side_effect=OSError('failure')):
                with self.assertRaises(OSError):
                    write_report(path, 'new')
            self.assertEqual(path.read_text(encoding='utf-8'), 'previous')
            self.assertEqual(list(Path(directory).iterdir()), [path])
