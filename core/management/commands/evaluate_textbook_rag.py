"""Evaluate page retrieval against the fixed, versioned textbook benchmark."""

import json
import hashlib
import math
import os
import statistics
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.ai_chat import (AIChatService, AI_DENSE_SEARCH_CANDIDATES, AI_LEXICAL_SEARCH_CANDIDATES,
                          AI_LEXICAL_RRF_WEIGHT, RRF_RANK_CONSTANT)
from core.rag_reranker import rerank_results, reranker_config
from core.rag_reports import write_report


def _rank(results, field, target):
    seen = set()
    for result in results:
        value = result.get(field)
        key = (field, str(value)) if value is not None else ("chunk", id(result))
        if key in seen:
            continue
        seen.add(key)
        if value == target:
            return len(seen)
    return 0


def _metrics(ranks):
    """Report page recall at candidate-pool cutoffs and ranking quality at 10."""
    cutoffs = (10, 50, 100)
    if not ranks:
        return {**{f"Recall@{cutoff}": 0.0 for cutoff in cutoffs},
                "MRR@10": 0.0, "nDCG@10": 0.0, "n": 0}
    n = len(ranks)
    result = {
        f"Recall@{cutoff}": round(
            sum(0 < rank <= cutoff for rank in ranks) / n, 4
        )
        for cutoff in cutoffs
    }
    result.update({
        "MRR@10": round(sum(1 / rank for rank in ranks if 0 < rank <= 10) / n, 4),
        "nDCG@10": round(
            sum(1 / math.log2(rank + 1) for rank in ranks if 0 < rank <= 10) / n,
            4,
        ),
        "n": n,
    })
    return result


def _top_hits(results):
    fields = ("page", "chapter", "section", "subsection", "chunk_index", "_rerank_rank")
    return [
        {field: result[field] for field in fields if result.get(field) is not None}
        for result in results[:10]
    ]


def _query_diagnostic(index, item, baseline, reranked, latency_ms=None):
    detail = {
        "index": index,
        "query": item["query"],
        "target": {"page": item["gold_page"], "section": item["section"]},
        "baseline": {
            "page_rank": _rank(baseline, "page", item["gold_page"]),
            "section_rank": _rank(baseline, "section", item["section"]),
            "top_hits": _top_hits(baseline),
        },
        "reranked": {
            "page_rank": _rank(reranked, "page", item["gold_page"]),
            "section_rank": _rank(reranked, "section", item["section"]),
            "top_hits": _top_hits(reranked),
        },
    }
    if latency_ms is not None:
        detail["latency_ms"] = round(latency_ms, 1)
    return detail


def _rerank_query(service, query, candidates, *, use_cache):
    """Use the production cache path or rerank an already retrieved pool once."""
    if use_cache:
        return service._search(query, k=10, use_cache=True)
    return rerank_results(query, candidates)


class Command(BaseCommand):
    help = "Run the fixed 40-question E5 + BM25 + cross-encoder benchmark."

    def add_arguments(self, parser):
        parser.add_argument(
            "--use-cache", action="store_true", help="Include the search cache in benchmark runs.",
        )
        parser.add_argument(
            "--output",
            help="Optional path for a JSON copy of the results.",
        )
        parser.add_argument(
            "--include-diagnostics",
            action="store_true",
            help="Include per-question ranks and the top ten page/section hits.",
        )

    def handle(self, *args, **options):
        benchmark_path = Path(settings.BASE_DIR) / "docs" / "rag_benchmark_v1.json"
        try:
            benchmark_bytes = benchmark_path.read_bytes()
            benchmark = json.loads(benchmark_bytes.decode("utf-8"))
            questions = benchmark["questions"]
        except (OSError, KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise CommandError(f"Cannot load benchmark: {exc}") from exc
        if len(questions) != 40:
            raise CommandError("Benchmark v1 must contain exactly 40 questions")
        if not all({"query", "section", "gold_page"} <= set(item) for item in questions):
            raise CommandError("Benchmark entries need query, section and gold_page")

        service = AIChatService()
        if not service.db or not service.bm25 or not service.bm25.count:
            raise CommandError("The textbook vector and BM25 indexes are unavailable")

        original_flag = os.environ.get("RAG_RERANKER_ENABLED")
        baseline_page, baseline_section = [], []
        reranked_page, reranked_section, latency_ms = [], [], []
        query_diagnostics = []
        reranker_used = 0
        try:
            os.environ["RAG_RERANKER_ENABLED"] = "0"
            for index, item in enumerate(questions, start=1):
                retrieval_started = time.perf_counter()
                baseline = service._search(item["query"], k=10, use_cache=options["use_cache"])
                retrieval_ms = (time.perf_counter() - retrieval_started) * 1000
                baseline_page.append(_rank(baseline, "page", item["gold_page"]))
                baseline_section.append(_rank(baseline, "section", item["section"]))

                os.environ["RAG_RERANKER_ENABLED"] = "1"
                started = time.perf_counter()
                reranked = _rerank_query(
                    service, item["query"], baseline, use_cache=options["use_cache"]
                )
                rerank_or_cache_ms = (time.perf_counter() - started) * 1000
                latency_ms.append(
                    rerank_or_cache_ms if options["use_cache"]
                    else retrieval_ms + rerank_or_cache_ms
                )
                reranker_used += int(any("_rerank_rank" in row for row in reranked))
                reranked_page.append(_rank(reranked, "page", item["gold_page"]))
                reranked_section.append(_rank(reranked, "section", item["section"]))
                if options["include_diagnostics"]:
                    query_diagnostics.append(_query_diagnostic(
                        index, item, baseline, reranked, latency_ms[-1]
                    ))
                os.environ["RAG_RERANKER_ENABLED"] = "0"
        finally:
            if original_flag is None:
                os.environ.pop("RAG_RERANKER_ENABLED", None)
            else:
                os.environ["RAG_RERANKER_ENABLED"] = original_flag

        holdout = sorted(range(0, len(questions), 4))
        dev = [index for index in range(len(questions)) if index not in holdout]
        splits = {"all": list(range(len(questions))), "dev": dev, "holdout": holdout}

        def by_split(ranks):
            return {name: _metrics([ranks[index] for index in indices]) for name, indices in splits.items()}

        sorted_latency = sorted(latency_ms)
        config = reranker_config()
        summary = {
            "benchmark_version": benchmark.get("version"),
            "benchmark_sha256": hashlib.sha256(benchmark_bytes).hexdigest(),
            "index_generation": service._index_version,
            "retrieval_profile": {"dense_candidates": AI_DENSE_SEARCH_CANDIDATES,
                                  "lexical_candidates": AI_LEXICAL_SEARCH_CANDIDATES,
                                  "lexical_weight": AI_LEXICAL_RRF_WEIGHT,
                                  "rrf_constant": RRF_RANK_CONSTANT},
            "gold_definition": benchmark.get("gold_definition"),
            "queries": len(questions),
            "search_cache_enabled": options["use_cache"],
            "holdout_indices": holdout,
            "index_vectors": service.db._collection.count(),
            "reranker_model": config["model"],
            "reranker_revision": config["revision"],
            "candidate_limit": config["candidate_limit"],
            "candidate_pool": config["candidate_pool"],
            "candidate_policy": config["candidate_policy"],
            "reranker_weight": config["weight"],
            "max_length": config["max_length"],
            "cpu_threads": config["cpu_threads"],
            "batch_size": config["batch_size"],
            "reranker_used_queries": reranker_used,
            "baseline_page": by_split(baseline_page),
            "reranked_page": by_split(reranked_page),
            "baseline_section": by_split(baseline_section),
            "reranked_section": by_split(reranked_section),
            "reranked_retrieval_latency_ms": {
                "p50": round(statistics.median(sorted_latency), 1),
                "p95": round(
                    sorted_latency[min(len(sorted_latency) - 1, math.ceil(0.95 * len(sorted_latency)) - 1)],
                    1,
                ),
                "mean": round(statistics.mean(sorted_latency), 1),
            },
        }
        if options["include_diagnostics"]:
            summary["query_diagnostics"] = query_diagnostics
        rendered = json.dumps(summary, ensure_ascii=False, indent=2)
        if options.get("output"):
            write_report(options["output"], rendered + "\n")
        self.stdout.write(rendered)
