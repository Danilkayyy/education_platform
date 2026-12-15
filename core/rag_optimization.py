"""Compare measured retrieval configurations using Pareto dominance."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class SearchPoint:
    candidates: int
    recall: float
    mrr: float
    ndcg: float
    latency_ms: float

    def __post_init__(self):
        if type(self.candidates) is not int or self.candidates < 1:
            raise ValueError('Candidate count must be a positive integer')
        for metric in (self.recall, self.mrr, self.ndcg):
            if not isinstance(metric, (float, int)) or not isfinite(metric) or not 0 <= metric <= 1:
                raise ValueError('Quality metrics must be finite values between zero and one')
        if not isinstance(self.latency_ms, (float, int)) or not isfinite(self.latency_ms) or self.latency_ms < 0:
            raise ValueError('Latency must be finite and nonnegative')


def dominates(left: SearchPoint, right: SearchPoint) -> bool:
    """Maximize quality metrics and minimize latency."""
    a = (left.recall, left.mrr, left.ndcg, -left.latency_ms)
    b = (right.recall, right.mrr, right.ndcg, -right.latency_ms)
    return all(x >= y for x, y in zip(a, b)) and any(x > y for x, y in zip(a, b))


def pareto_front(points):
    points = list(points)
    return sorted(
        (point for point in points if not any(dominates(other, point) for other in points)),
        key=lambda point: point.candidates,
    )


def select_configuration(points, min_recall=0.8, max_latency_ms=4000):
    """Select the highest-quality feasible point, breaking ties by speed and K."""
    if not isfinite(min_recall) or not 0 <= min_recall <= 1:
        raise ValueError('Recall threshold must be between zero and one')
    if not isfinite(max_latency_ms) or max_latency_ms <= 0:
        raise ValueError('Latency threshold must be positive')
    feasible = [
        point for point in pareto_front(points)
        if point.recall > min_recall and point.latency_ms < max_latency_ms
    ]
    return max(feasible, key=lambda p: (p.recall, p.mrr, p.ndcg, -p.latency_ms, -p.candidates), default=None)
