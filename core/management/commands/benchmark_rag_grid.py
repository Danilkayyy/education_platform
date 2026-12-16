"""Run a sequential, uncached candidate and fusion-weight sweep."""

import math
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


@contextmanager
def reranker_weight(weight):
    previous = os.environ.get('RAG_RERANKER_WEIGHT')
    os.environ['RAG_RERANKER_WEIGHT'] = str(weight)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop('RAG_RERANKER_WEIGHT', None)
        else:
            os.environ['RAG_RERANKER_WEIGHT'] = previous


class Command(BaseCommand):
    help = 'Benchmark candidate limits and reranker/RRF weights sequentially.'

    def add_arguments(self, parser):
        parser.add_argument('--candidates', nargs='+', type=int, default=[20, 30, 40, 50, 60, 70])
        parser.add_argument('--weights', nargs='+', type=float, default=[1.0])
        parser.add_argument('--output-dir', required=True)
        parser.add_argument('--overwrite', action='store_true')

    def handle(self, *args, **options):
        counts = options['candidates']
        weights = options['weights']
        if not counts or len(set(counts)) != len(counts) or any(not 10 <= k <= 100 for k in counts):
            raise CommandError('Candidate counts must be unique integers between 10 and 100')
        if (
            not weights
            or len(set(weights)) != len(weights)
            or any(not math.isfinite(weight) or not 0.0 <= weight <= 1.0 for weight in weights)
        ):
            raise CommandError('Reranker weights must be unique finite values between 0 and 1')
        directory = Path(options['output_dir'])
        directory.mkdir(parents=True, exist_ok=True)
        configurations = [(k, weight) for k in counts for weight in weights]
        include_weight = len(weights) > 1 or weights[0] != 1.0
        targets = [
            directory / (f'k-{k}-w-{weight:g}.json' if include_weight else f'k-{k}.json')
            for k, weight in configurations
        ]
        if not options['overwrite'] and any(path.exists() for path in targets):
            raise CommandError('A report already exists; choose another directory or use --overwrite')
        for (k, weight), target in zip(configurations, targets):
            with TemporaryDirectory(dir=directory) as temporary:
                staged = Path(temporary) / 'report.json'
                with candidate_count(k), reranker_weight(weight):
                    call_command('evaluate_textbook_rag', output=str(staged), stdout=StringIO())
                if options['overwrite']:
                    os.replace(staged, target)
                else:
                    try:
                        os.link(staged, target)
                    except FileExistsError as exc:
                        raise CommandError(f'Report already exists: {target}') from exc
            self.stdout.write(f'Saved {target}')
