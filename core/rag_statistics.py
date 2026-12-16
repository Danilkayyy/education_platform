"""Small deterministic statistics helpers for paired retrieval experiments."""

import math
import random
from typing import Sequence


def _percentile(sorted_values, quantile):
    """Linearly interpolate a percentile in an already sorted sample."""
    position = (len(sorted_values) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    fraction = position - lower
    return sorted_values[lower] * (1 - fraction) + sorted_values[upper] * fraction


def paired_bootstrap_mean_delta(
    baseline: Sequence[float],
    candidate: Sequence[float],
    *,
    samples: int = 10_000,
    confidence: float = 0.95,
    seed: int = 0,
):
    """Estimate candidate-minus-baseline mean with a paired percentile interval.

    Each position in both sequences must refer to the same query. Resampling
    query indices as pairs preserves that relationship and makes the result
    reproducible for a fixed seed and input order.
    """
    if not baseline or len(baseline) != len(candidate):
        raise ValueError("Paired samples must be non-empty and have equal length")
    if type(samples) is not int or samples < 1:
        raise ValueError("Bootstrap sample count must be a positive integer")
    if type(seed) is not int:
        raise ValueError("Bootstrap seed must be an integer")
    if (not isinstance(confidence, (int, float)) or isinstance(confidence, bool)
            or not math.isfinite(confidence) or not 0 < confidence < 1):
        raise ValueError("Confidence must be finite and between zero and one")

    deltas = []
    for before, after in zip(baseline, candidate):
        if (not isinstance(before, (int, float)) or isinstance(before, bool)
                or not math.isfinite(before)):
            raise ValueError("Paired metrics must be finite numbers")
        if (not isinstance(after, (int, float)) or isinstance(after, bool)
                or not math.isfinite(after)):
            raise ValueError("Paired metrics must be finite numbers")
        deltas.append(float(after) - float(before))

    rng = random.Random(seed)
    count = len(deltas)
    bootstrap_means = sorted(
        sum(deltas[rng.randrange(count)] for _ in range(count)) / count
        for _ in range(samples)
    )
    tail = (1 - confidence) / 2
    return {
        "n": count,
        "samples": samples,
        "confidence": float(confidence),
        "mean_delta": sum(deltas) / count,
        "ci_low": _percentile(bootstrap_means, tail),
        "ci_high": _percentile(bootstrap_means, 1 - tail),
    }
