"""Paired quality comparison for reranker configuration reports."""

import math

from core.management.commands.select_rag_configuration import COMPARISON_FIELDS
from core.rag_statistics import (
    paired_bootstrap_mean_delta, paired_bootstrap_quantile_delta,
)


_PAGE_METRICS = ("Recall@10", "Recall@50", "Recall@100", "MRR@10", "nDCG@10")



def _profile(report):
    try:
        profile = {field: report[field] for field in COMPARISON_FIELDS}
        profile["candidate_limit"] = report["candidate_limit"]
        if report["search_cache_enabled"]:
            raise ValueError("Reports must disable the search cache")
        if report["reranker_used_queries"] != report["queries"]:
            raise ValueError("Reports must use the reranker for every query")
        if not report["queries"]:
            raise ValueError("Reports must contain queries")
    except (KeyError, TypeError) as exc:
        raise ValueError(f"Incomplete benchmark report: {exc}") from exc
    return profile


def _rank_metrics(rank):
    return {
        "Recall@10": float(0 < rank <= 10),
        "Recall@50": float(0 < rank <= 50),
        "Recall@100": float(0 < rank <= 100),
        "MRR@10": 1 / rank if 0 < rank <= 10 else 0.0,
        "nDCG@10": 1 / math.log2(rank + 1) if 0 < rank <= 10 else 0.0,
    }


def _paired_query_metrics(reference, candidate):
    if len(reference) != len(candidate) or not reference:
        raise ValueError("Reports must contain the same non-empty query set")
    metric_pairs = {}
    for first, second in zip(reference, candidate):
        if (first.get("index"), first.get("query"), first.get("target")) != (
                second.get("index"), second.get("query"), second.get("target")):
            raise ValueError("Reports have different question order or labels")
        for branch in ("baseline", "reranked"):
            for field in ("page_rank", "section_rank"):
                rank_a = first.get(branch, {}).get(field)
                rank_b = second.get(branch, {}).get(field)
                if type(rank_a) is not int or rank_a < 0 or type(rank_b) is not int or rank_b < 0:
                    raise ValueError("Query diagnostics contain invalid ranks")
                values_a = _rank_metrics(rank_a)
                values_b = _rank_metrics(rank_b)
                for name in _PAGE_METRICS:
                    key = f"{branch}.{field}.{name}"
                    metric_pairs.setdefault(key, ([], []))
                    metric_pairs[key][0].append(values_a[name])
                    metric_pairs[key][1].append(values_b[name])
    return metric_pairs


def compare_rag_reports(reference, candidate, *, samples=20_000, confidence=0.95, seed=0):
    """Return paired bootstrap intervals for query-level ranking metric deltas."""
    first_profile = _profile(reference)
    second_profile = _profile(candidate)
    if first_profile == second_profile:
        raise ValueError("Reports use the same candidate limit")
    first_profile.pop("candidate_limit")
    second_profile.pop("candidate_limit")
    if first_profile != second_profile:
        raise ValueError("Reports have different benchmark or retrieval settings")

    if reference.get("benchmark_sha256") != candidate.get("benchmark_sha256"):
        raise ValueError("Reports use different benchmark data")
    if reference.get("queries") != candidate.get("queries"):
        raise ValueError("Reports use different query counts")
    try:
        first_diagnostics = reference["query_diagnostics"]
        second_diagnostics = candidate["query_diagnostics"]
        if len(first_diagnostics) != reference["queries"]:
            raise ValueError("Reference diagnostics are incomplete")
        if len(second_diagnostics) != candidate["queries"]:
            raise ValueError("Candidate diagnostics are incomplete")
        pairs = _paired_query_metrics(first_diagnostics, second_diagnostics)
    except KeyError as exc:
        raise ValueError("Reports need --include-diagnostics") from exc

    metrics = {}
    for index, (name, (before, after)) in enumerate(pairs.items()):
        interval = paired_bootstrap_mean_delta(
            before, after, samples=samples, confidence=confidence, seed=seed + index
        )
        metrics[name] = {
            key: round(value, 6) if isinstance(value, float) else value
            for key, value in interval.items()
        }
    latency = {
        "reference_p95": reference["reranked_retrieval_latency_ms"]["p95"],
        "candidate_p95": candidate["reranked_retrieval_latency_ms"]["p95"],
        "delta_p95": round(
            candidate["reranked_retrieval_latency_ms"]["p95"]
            - reference["reranked_retrieval_latency_ms"]["p95"], 1
        ),
    }
    diagnostics = (
        reference["query_diagnostics"], candidate["query_diagnostics"]
    )
    has_query_latency = any(
        "latency_ms" in row
        for report_rows in diagnostics
        for row in report_rows
    )
    if has_query_latency:
        if not all("latency_ms" in row for report_rows in diagnostics for row in report_rows):
            raise ValueError("Per-query latency samples are incomplete")
        interval = paired_bootstrap_quantile_delta(
            [row["latency_ms"] for row in diagnostics[0]],
            [row["latency_ms"] for row in diagnostics[1]],
            quantile=0.95,
            samples=samples,
            confidence=confidence,
            seed=seed + len(metrics),
        )
        latency["paired_p95_bootstrap"] = {
            key: round(value, 3) if isinstance(value, float) else value
            for key, value in interval.items()
        }

    return {
        "reference_candidate_limit": reference["candidate_limit"],
        "candidate_limit": candidate["candidate_limit"],
        "queries": reference["queries"],
        "samples": samples,
        "confidence": confidence,
        "delta_convention": "candidate minus reference",
        "metrics": metrics,
        "latency_ms": latency,
    }
