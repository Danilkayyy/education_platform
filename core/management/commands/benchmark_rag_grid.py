"""Run a sequential, uncached candidate-count sweep for the fixed benchmark."""

import os
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import contextmanager

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError


@contextmanager
def candidate_count(count):
    previous = os.environ.get('RAG_RERANKER_CANDIDATES')
    os.environ['RAG_RERANKER_CANDIDATES'] = str(count)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop('RAG_RERANKER_CANDIDATES', None)
        else:
            os.environ['RAG_RERANKER_CANDIDATES'] = previous


class Command(BaseCommand):
    help = 'Benchmark several reranker candidate counts sequentially.'

    def add_arguments(self, parser):
        parser.add_argument('--candidates', nargs='+', type=int, default=[20, 30, 40, 50, 60, 70])
        parser.add_argument('--output-dir', required=True)
        parser.add_argument('--overwrite', action='store_true')

    def handle(self, *args, **options):
        counts = options['candidates']
        if not counts or len(set(counts)) != len(counts) or any(not 10 <= k <= 100 for k in counts):
            raise CommandError('Candidate counts must be unique integers between 10 and 100')
        directory = Path(options['output_dir'])
        directory.mkdir(parents=True, exist_ok=True)
        targets = [directory / f'k-{k}.json' for k in counts]
        if not options['overwrite'] and any(path.exists() for path in targets):
            raise CommandError('A report already exists; choose another directory or use --overwrite')
        for k, target in zip(counts, targets):
            with TemporaryDirectory(dir=directory) as temporary:
                staged = Path(temporary) / 'report.json'
                with candidate_count(k):
                    call_command('evaluate_textbook_rag', output=str(staged), stdout=StringIO())
                if options['overwrite']:
                    os.replace(staged, target)
                else:
                    try:
                        os.link(staged, target)
                    except FileExistsError as exc:
                        raise CommandError(f'Report already exists: {target}') from exc
            self.stdout.write(f'Saved {target}')
