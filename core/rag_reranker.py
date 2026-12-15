"""CPU cross-encoder reranking for the textbook retrieval pipeline."""

import logging
import math
import os
import threading
import time
from typing import Callable, Dict, List, Optional, Sequence

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
_DEFAULT_REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
_RRF_CONSTANT = 3
_MODEL = None
_MODEL_LOCK = threading.Lock()
_PREDICT_LOCK = threading.Lock()


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def candidate_limit() -> int:
    """Return the configured maximum number of cross-encoder candidates."""
    return _env_int("RAG_RERANKER_CANDIDATES", 50, 10, 100)


def reranker_config() -> Dict:
    """Return effective settings used by the runtime and benchmark reports."""
    return {
        'model': os.environ.get('RAG_RERANKER_MODEL', _DEFAULT_MODEL).strip(),
        'revision': os.environ.get('RAG_RERANKER_REVISION', _DEFAULT_REVISION).strip(),
        'candidate_limit': candidate_limit(),
        'max_length': _env_int('RAG_RERANKER_MAX_LENGTH', 192, 64, 512),
        'cpu_threads': _env_int('RAG_RERANKER_CPU_THREADS', 2, 1, 8),
        'batch_size': _env_int('RAG_RERANKER_BATCH_SIZE', 32, 1, 128),
    }


def _is_enabled(override: Optional[bool] = None) -> bool:
    if override is not None:
        return override
    value = os.environ.get("RAG_RERANKER_ENABLED", "1").strip().lower()
    return value not in {"0", "false", "no", "off"}


def _get_model():
    global _MODEL
    if _MODEL is None:
        with _MODEL_LOCK:
            if _MODEL is None:
                import torch
                from sentence_transformers import CrossEncoder

                config = reranker_config()
                torch.set_num_threads(config["cpu_threads"])
                model_name = config["model"]
                revision = config["revision"]
                _MODEL = CrossEncoder(
                    model_name,
                    revision=revision or None,
                    device="cpu",
                    max_length=config["max_length"],
                    local_files_only=os.environ.get("RAG_RERANKER_LOCAL_FILES_ONLY", "1").lower()
                    not in {"0", "false", "no", "off"},
                )
                logger.info("Textbook cross-encoder loaded: %s", model_name)
    return _MODEL


def warm_reranker() -> bool:
    """Load the model in the dedicated AI worker before it receives jobs."""
    if not _is_enabled():
        return False
    try:
        _get_model()
        return True
    except Exception as exc:
        logger.warning("Textbook reranker warm-up failed (%s)", type(exc).__name__)
        return False


def _page_key(result: Dict, index: int):
    page = result.get("page")
    if page is None:
        return ("chunk", index)
    return ("page", str(page))


def _rank_unique_pages(results: Sequence[Dict], scores: Sequence[float]) -> List[Dict]:
    if len(results) != len(scores):
        raise ValueError("Cross-encoder returned an unexpected number of scores")

    ranked_indices = sorted(
        range(len(results)),
        key=lambda index: (-float(scores[index]), index),
    )
    output = []
    seen_pages = set()
    for index in ranked_indices:
        key = _page_key(results[index], index)
        if key in seen_pages:
            continue
        seen_pages.add(key)
        result = dict(results[index])
        page_rank = len(output) + 1
        result["_rerank_rank"] = page_rank
        result["_rrf_score"] = 1.0 / (_RRF_CONSTANT + page_rank)
        output.append(result)
    return output


def rerank_results(
    query: str,
    results: List[Dict],
    *,
    predictor: Optional[Callable[[List], Sequence[float]]] = None,
    enabled: Optional[bool] = None,
) -> List[Dict]:
    """Rerank the first-stage candidates and keep the best chunk per page.

    The optional predictor is only used by deterministic unit tests. Production
    loads one CPU cross-encoder lazily in the dedicated AI worker.
    """
    if not results or not query.strip() or not _is_enabled(enabled):
        return results

    candidates = results[:candidate_limit()]
    if len(candidates) < 2:
        return results

    pairs = []
    for result in candidates:
        heading = " ".join(
            str(result.get(field) or "")
            for field in ("title", "chapter", "section", "subsection")
        ).strip()
        text = (result.get("text") or "")[:2500]
        pairs.append((query, f"{heading}\n{text}" if heading else text))

    started = time.monotonic()
    try:
        if predictor is None:
            model = _get_model()
            with _PREDICT_LOCK:
                scores = model.predict(
                    pairs,
                    batch_size=_env_int("RAG_RERANKER_BATCH_SIZE", 32, 1, 128),
                    show_progress_bar=False,
                )
        else:
            scores = predictor(pairs)
        scores = [float(score) for score in scores]
        if any(not math.isfinite(score) for score in scores):
            raise ValueError("Cross-encoder returned a non-finite score")
        ranked = _rank_unique_pages(candidates, scores)
    except Exception as exc:
        logger.warning("Textbook reranker unavailable (%s); using hybrid ranking", type(exc).__name__)
        return results

    elapsed_ms = (time.monotonic() - started) * 1000
    logger.info(
        "Textbook reranking completed: candidates=%s pages=%s elapsed_ms=%.1f",
        len(candidates),
        len(ranked),
        elapsed_ms,
    )
    return ranked
