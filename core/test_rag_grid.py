import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase
from io import StringIO


class RerankerGridTests(SimpleTestCase):
    def test_runs_each_count_and_restores_environment(self):
        seen = []

        def evaluate(name, **kwargs):
            seen.append(os.environ['RAG_RERANKER_CANDIDATES'])
            Path(kwargs['output']).write_text('{}', encoding='utf-8')

        with TemporaryDirectory() as directory, patch.dict(os.environ, {'RAG_RERANKER_CANDIDATES': '17'}):
            with patch('core.management.commands.benchmark_rag_grid.call_command', side_effect=evaluate):
                call_command('benchmark_rag_grid', candidates=[20, 50], output_dir=directory, stdout=StringIO())
            self.assertEqual(os.environ['RAG_RERANKER_CANDIDATES'], '17')
            self.assertEqual(seen, ['20', '50'])
            self.assertTrue((Path(directory) / 'k-50.json').is_file())

    def test_existing_reports_are_preserved(self):
        with TemporaryDirectory() as directory:
            report = Path(directory) / 'k-20.json'
            report.write_text('previous', encoding='utf-8')
            with self.assertRaises(CommandError):
                call_command('benchmark_rag_grid', candidates=[20], output_dir=directory)
            self.assertEqual(report.read_text(encoding='utf-8'), 'previous')
