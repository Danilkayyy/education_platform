"""Select a Pareto-efficient configuration from comparable benchmark reports."""

import json
from dataclasses import asdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.rag_optimization import SearchPoint, pareto_front, select_configuration

COMPARISON_FIELDS = (
    'benchmark_sha256', 'index_generation', 'index_vectors', 'queries',
    'reranker_model', 'reranker_revision', 'max_length', 'cpu_threads',
    'batch_size', 'retrieval_profile', 'candidate_pool',
    'candidate_policy', 'reranker_weight',
)


def read_points(paths):
    points = []
    reference = None
    for path in paths:
        try:
            report = json.loads(Path(path).read_text(encoding='utf-8'))
            identity = {field: report[field] for field in COMPARISON_FIELDS}
            if report['search_cache_enabled'] or report['reranker_used_queries'] != report['queries']:
                raise ValueError('Reports must use uncached retrieval and the reranker for every query')
            if reference is not None and identity != reference:
                raise ValueError('Reports have different benchmark or retrieval settings')
            reference = identity
            metrics = report['reranked_page']['all']
            if metrics['n'] != report['queries'] or not report['queries']:
                raise ValueError('Incomplete benchmark')
            point = SearchPoint(report['candidate_limit'], metrics['Recall@10'],
                                metrics['MRR@10'], metrics['nDCG@10'],
                                report['reranked_retrieval_latency_ms']['p95'])
            if any(previous.candidates == point.candidates for previous in points):
                raise ValueError('Duplicate candidate count')
            points.append(point)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'{path}: {exc}') from exc
    return points


class Command(BaseCommand):
    help = 'Compare uncached RAG benchmark reports using quality and p95 retrieval latency.'

    def add_arguments(self, parser):
        parser.add_argument('reports', nargs='+')
        parser.add_argument('--min-recall', type=float, default=0.8)
        parser.add_argument('--max-latency-ms', type=float, default=4000)

    def handle(self, *args, **options):
        try:
            points = read_points(options['reports'])
            frontier = pareto_front(points)
            selected = select_configuration(points, options['min_recall'], options['max_latency_ms'])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        result = {
            'latency_measure': 'p95 reranked retrieval, milliseconds',
            'constraints': {'recall_strictly_greater_than': options['min_recall'],
                            'latency_strictly_less_than_ms': options['max_latency_ms']},
            'pareto_front': [asdict(point) for point in frontier],
            'selected': asdict(selected) if selected else None,
        }
        self.stdout.write(json.dumps(result, indent=2))
