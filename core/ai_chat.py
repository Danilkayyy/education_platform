import asyncio
import logging
import math
import os
import re
import threading
import time
import hashlib
import json
from collections import OrderedDict
from datetime import datetime
from typing import Dict, List, Optional

import fitz
from django.conf import settings
from django.core.cache import cache
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage

from .rag_summary import extract_summary
from .rag_text import truncate_context
from .rag_index import resolve_index
from .rag_navigation import requested_toc_reference
from .rag_retrieval import BM25Index, document_key
from .rag_reranker import candidate_limit, candidate_pool_limit, rerank_results, reranker_config
from .textbook_embeddings import _clean_text, _get_embeddings
from .qwen_client import (
    QWEN_API_KEY,
    QWEN_API_TIMEOUT_SECONDS,
    QWEN_MODEL,
    complete_chat,
)

logger = logging.getLogger(__name__)

def _read_search_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, default))
    except (TypeError, ValueError):
        logger.warning('Invalid %s; using %s', name, default)
        return default
    return min(maximum, max(minimum, value))


def _read_search_weight(name: str, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(os.environ.get(name, default))
    except (TypeError, ValueError):
        logger.warning('Invalid %s; using %s', name, default)
        return default
    if not math.isfinite(value):
        logger.warning('Non-finite %s; using %s', name, default)
        return default
    return min(maximum, max(minimum, value))


# Defaults are benchmarked; environment overrides support reproducible tuning.
RRF_RANK_CONSTANT = _read_search_int('RAG_RRF_RANK_CONSTANT', 3, 1, 100)
AI_LEXICAL_RRF_WEIGHT = _read_search_weight('RAG_LEXICAL_RRF_WEIGHT', 0.75, 0.0, 2.0)
AI_DENSE_SEARCH_CANDIDATES = _read_search_int('RAG_DENSE_SEARCH_CANDIDATES', 50, 10, 200)
AI_LEXICAL_SEARCH_CANDIDATES = _read_search_int('RAG_LEXICAL_SEARCH_CANDIDATES', 50, 10, 200)
AI_CONTEXT_MAX_RESULTS = 7
AI_CONTEXT_MAX_CHARS = 8000
AI_CONTEXT_RESULT_MAX_CHARS = 1000
AI_CONTEXT_PAGE_WEIGHT = 0.10
AI_CONTEXT_SECTION_WEIGHT = 0.05
AI_HISTORY_MAX_USERS = 1000

_DEFINITION_QUESTION = re.compile(r"^(?:что такое|что представляет собой|дай определение)\s+\S", re.IGNORECASE)
_SOURCE_REFERENCE = re.compile(r"\[(\d+)\]")
_PAGE_REFERENCE = re.compile(
    r"(?<!\w)(?:стр(?:аниц[а-яё]*)?\.?|с\.|page|pg\.?)\s*[№#]?\s*(?P<page>\d+)"
    r"(?P<remainder>\s*(?:[,;/–—-]|\bи\b)\s*\d+)?",
    re.IGNORECASE,
)

_SEARCH_CACHE_VERSION = 3
_SEARCH_CACHE_TTL_SECONDS = 90


def _search_cache_key(query: str, k: int, index_version: str = "") -> str:
    enabled = os.environ.get("RAG_RERANKER_ENABLED", "1").strip().lower()
    profile = {
        "k": int(k),
        "index_version": index_version,
        "dense_candidates": AI_DENSE_SEARCH_CANDIDATES,
        "lexical_candidates": AI_LEXICAL_SEARCH_CANDIDATES,
        "lexical_weight": AI_LEXICAL_RRF_WEIGHT,
        "rrf_constant": RRF_RANK_CONSTANT,
        "reranker_enabled": enabled not in {"0", "false", "no", "off"},
        "reranker": reranker_config(),
    }
    payload = json.dumps(
        [_SEARCH_CACHE_VERSION, query.strip(), profile],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"textbook-rag-search:v{_SEARCH_CACHE_VERSION}:{digest}"


class AIChatService:
    def __init__(self):
        self.chroma_dir = os.path.join(settings.BASE_DIR, "core", "chroma_db")
        self.pdf_path = os.path.join(settings.MEDIA_ROOT, "textbook", "base.pdf")
        self.user_histories: OrderedDict[str, List] = OrderedDict()
        self.db = None
        self.retriever = None
        self.bm25 = None
        self.toc_entries: List[Dict] = []
        self._status_cache = None
        self._status_cache_expires_at = 0.0
        self._status_cache_lock = threading.Lock()
        self._index_lock = threading.RLock()
        self._index_version = ""
        self._load_chroma()
        self._load_toc()

    def _load_chroma(self) -> bool:
        try:
            path, version = resolve_index(self.chroma_dir)
            if not path.is_dir():
                logger.warning("Chroma directory not found: %s", path)
                return False
            embedding = _get_embeddings()
            db = Chroma(
                persist_directory=str(path),
                embedding_function=embedding,
                collection_name="textbook",
            )
            retriever = db.as_retriever(search_kwargs={"k": 10})
            payload = db._collection.get(include=["documents", "metadatas"])
            bm25 = BM25Index.from_payload(payload)
            documents = {
                doc_id: Document(id=doc_id, page_content=text, metadata=metadata or {})
                for doc_id, text, metadata in zip(
                    payload["ids"], payload["documents"], payload["metadatas"], strict=True
                )
                if text is not None
            }
            if not documents:
                raise RuntimeError("The textbook index is empty")
            # Replace the snapshot only after the new generation is fully loaded.
            self.db, self.retriever, self.bm25 = db, retriever, bm25
            self._dense_documents = (db, embedding, documents)
            self._index_version = version
            logger.info("Chroma generation %s loaded, documents: %s", version, len(documents))
            return True
        except Exception:
            logger.exception("Error loading Chroma")
            return False

    def _refresh_index(self) -> None:
        try:
            _, version = resolve_index(self.chroma_dir)
        except (OSError, ValueError):
            logger.exception("Cannot resolve published RAG index")
            return
        if version != self._index_version and self._load_chroma():
            self._load_toc()

    def _load_toc(self) -> None:
        self.toc_entries = []
        if not os.path.exists(self.pdf_path):
            return

        try:
            with fitz.open(self.pdf_path) as pdf:
                raw_toc = pdf.get_toc(simple=False)
        except Exception as exc:
            logger.error("Error loading PDF TOC: %s", exc)
            return

        for item in raw_toc:
            if len(item) < 3:
                continue
            level = item[0]
            title = self._normalize_toc_title(item[1] or "")
            page = item[2]
            if page is None or page < 1:
                continue
            self.toc_entries.append(
                {
                    "level": level,
                    "title": title,
                    "page": page,
                    "chapter_number": self._extract_number_from_title(title, expected_depth=0),
                    "section_number": self._extract_number_from_title(title, expected_depth=1),
                }
            )

    def reload_chroma(self) -> None:
        with self._index_lock:
            self._load_chroma()
            self._load_toc()
            with self._status_cache_lock:
                self._status_cache = None
                self._status_cache_expires_at = 0.0

    def _normalize_toc_title(self, title: str) -> str:
        title = title.replace("\t", " ").replace("\r", " ").replace("\n", " ")
        title = re.sub(r"\s+", " ", title).strip()
        return _clean_text(title)

    def _extract_number_from_title(self, title: str, expected_depth: int) -> Optional[str]:
        match = re.match(r"^\s*(\d+(?:\.\d+)*)", title)
        if not match:
            if expected_depth == 0:
                chapter = re.search(r"гл\w*\s+(\d+)", title.lower())
                if chapter:
                    return chapter.group(1)
            return None

        number = match.group(1)
        if number.count(".") == expected_depth:
            return number
        if expected_depth == 0 and "." in number:
            return number.split(".")[0]
        return None

    def _extract_metadata_from_chunk(self, text: str, source_metadata: Optional[Dict] = None) -> Dict:
        metadata = {
            "page": None,
            "chapter": None,
            "section": None,
            "subsection": None,
            "title": None,
        }
        if source_metadata:
            metadata.update(
                {
                    "page": source_metadata.get("page"),
                    "chapter": source_metadata.get("chapter"),
                    "section": source_metadata.get("section"),
                    "subsection": source_metadata.get("subsection"),
                    "title": source_metadata.get("title"),
                }
            )

        if metadata["page"] is None:
            page_match = re.search(r"\[СТР:(\d+)\]", text)
            if page_match:
                metadata["page"] = int(page_match.group(1))

        if metadata["chapter"] is None:
            chapter_match = re.search(r"\[ГЛ:(\d+(?:\.\d+)?)\]", text)
            if chapter_match:
                metadata["chapter"] = chapter_match.group(1)

        if metadata["section"] is None:
            section_match = re.search(r"\[РЗД:(\d+\.\d+)\]", text)
            if section_match:
                metadata["section"] = section_match.group(1)

        if metadata["subsection"] is None:
            subsection_match = re.search(r"\[ПДР:(\d+\.\d+\.\d+)\]", text)
            if subsection_match:
                metadata["subsection"] = subsection_match.group(1)

        if metadata["title"] is None:
            title_match = re.search(r"\[([А-ЯЁ][^\]]{3,80})\]", text)
            if title_match and not title_match.group(1).startswith(("СТР", "ГЛ", "РЗД", "ПДР")):
                metadata["title"] = title_match.group(1)

        return metadata

    def _is_readable_title(self, title: Optional[str]) -> bool:
        if not title:
            return False
        if "пїЅ" in title:
            return False
        return bool(re.search(r"[A-Za-zА-Яа-я]", title)) and len(title.strip()) >= 4

    def _build_citation(self, result: Dict) -> str:
        parts = []
        if result["chapter"]:
            parts.append(f"глава {result['chapter']}")
        if result["section"]:
            parts.append(f"раздел {result['section']}")
        if result["page"]:
            parts.append(f"стр. {result['page']}")
        return ", ".join(parts)

    def _query_variants(self, query: str) -> List[str]:
        query = query.strip()
        return [query] if query else []

    def _similarity_search(self, query: str, k: int) -> List[Document]:
        if k <= 0:
            return []
        store = self.db
        cached = getattr(self, "_dense_documents", None)
        if cached is None or cached[0] is not store:
            return store.similarity_search(query, k=k)

        _, embedding, documents = cached
        if not documents:
            return []
        query_vector = embedding.embed_query(query)
        result = store._collection.query(
            query_embeddings=[query_vector], n_results=min(k, len(documents)), include=[]
        )
        try:
            return [documents[doc_id] for doc_id in result["ids"][0]]
        except KeyError:
            # A newly inserted ID may not be in the snapshot yet.
            return store.similarity_search_by_vector(query_vector, k=k)

    def _search(self, query: str, k: int = 10, *, use_cache: bool = True, timings=None) -> List[Dict]:
        # Keep a search on one coherent dense/BM25 snapshot during publication.
        with self._index_lock:
            self._refresh_index()
            return self._search_snapshot(query, k, use_cache=use_cache, timings=timings)

    def _search_snapshot(self, query: str, k: int = 10, *, use_cache: bool = True, timings=None) -> List[Dict]:
        def measured(name, function, *args, **kwargs):
            if timings is None:
                return function(*args, **kwargs)
            started = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                timings[name] = timings.get(name, 0.0) + (time.perf_counter() - started) * 1000

        if not self.db and not self.bm25:
            return []

        cache_key = _search_cache_key(query, k, getattr(self, "_index_version", ""))
        if use_cache:
            try:
                cached = cache.get(cache_key)
                if isinstance(cached, list):
                    return [dict(result) for result in cached]
            except Exception as exc:
                logger.debug("RAG search cache read failed (%s)", type(exc).__name__)

        ranked = {}
        first_seen = 0

        def add_result(
            text: str,
            source_metadata: Optional[Dict],
            rank: int,
            weight: float = 1.0,
        ) -> None:
            nonlocal first_seen
            text = (text or "").strip()
            metadata = self._extract_metadata_from_chunk(text, source_metadata)
            key = document_key(text, source_metadata or metadata)
            result = ranked.get(key)
            if result is None:
                result = {
                    "text": text,
                    "page": metadata["page"],
                    "chapter": metadata["chapter"],
                    "section": metadata["section"],
                    "subsection": metadata["subsection"],
                    "title": metadata["title"],
                    "_rrf_score": 0.0,
                    "_first_seen": first_seen,
                }
                ranked[key] = result
                first_seen += 1
            result["_rrf_score"] += weight / (RRF_RANK_CONSTANT + rank)

        try:
            pool_size = max(k * 5, AI_CONTEXT_MAX_RESULTS, candidate_pool_limit())
            degraded = False
            for variant in self._query_variants(query):
                if self.db:
                    try:
                        docs = measured('dense', self._similarity_search,
                            variant,
                            k=max(AI_DENSE_SEARCH_CANDIDATES, pool_size),
                        )
                    except Exception as exc:
                        degraded = True
                        docs = []
                        logger.warning("Dense search unavailable (%s)", type(exc).__name__)
                    for rank, doc in enumerate(docs, start=1):
                        add_result(doc.page_content, doc.metadata, rank)
                else:
                    degraded = True

                if self.bm25:
                    try:
                        lexical_results = measured('lexical', self.bm25.search,
                            variant,
                            k=max(AI_LEXICAL_SEARCH_CANDIDATES, pool_size),
                        )
                    except Exception as exc:
                        degraded = True
                        lexical_results = []
                        logger.warning("Lexical search unavailable (%s)", type(exc).__name__)
                    for rank, result in enumerate(lexical_results, start=1):
                        add_result(
                            result["text"],
                            result["metadata"],
                            rank,
                            weight=AI_LEXICAL_RRF_WEIGHT,
                        )

            ordered = sorted(
                ranked.values(),
                key=lambda result: (-result["_rrf_score"], result["_first_seen"]),
            )
            results = measured('rerank', rerank_results,
                query, ordered[:pool_size]
            )
            # A partial result must not mask recovery of the failed branch.
            if results and not degraded and use_cache:
                try:
                    cache.set(
                        cache_key,
                        [dict(result) for result in results],
                        timeout=_SEARCH_CACHE_TTL_SECONDS,
                    )
                except Exception as exc:
                    logger.debug(
                        "RAG search cache write failed (%s)", type(exc).__name__
                    )
            return results
        except Exception as exc:
            logger.error("Search error: %s", exc)
            return []

    def _format_search_result_header(self, result: Dict, index: int) -> str:
        parts = []
        citation = self._build_citation(result)
        if citation:
            parts.append(citation)
        if self._is_readable_title(result["title"]):
            parts.append(result["title"])

        return f"[{index}] {' | '.join(parts)}" if parts else f"[{index}] фрагмент учебника"

    def _definition_source(self, question: str, results: List[Dict]) -> Optional[Dict]:
        if not _DEFINITION_QUESTION.match(question):
            return None

        section = results[0].get("section")
        cached = getattr(self, "_dense_documents", None)
        if not section or cached is None or cached[0] is not self.db:
            return None

        entry = next((item for item in self.toc_entries if item.get("section_number") == section), None)
        if entry is None:
            return None

        page = entry["page"]
        # A section can start partway down the page, after text from the preceding section.
        heading = re.compile(rf"(?<![\d.]){re.escape(section)}\.?\s+[а-яё]", re.IGNORECASE)
        for document in cached[2].values():
            if str(document.metadata.get("page")) != str(page):
                continue
            match = heading.search(document.page_content)
            if match:
                return {
                    "page": page,
                    "chapter": entry["chapter_number"],
                    "section": section,
                    "subsection": None,
                    "title": entry["title"],
                    "text": document.page_content[match.start():],
                }
        return None

    def _select_context_results(
        self,
        results: List[Dict],
        max_results: int = AI_CONTEXT_MAX_RESULTS,
        max_chars: int = AI_CONTEXT_MAX_CHARS,
        *,
        preferred_page: Optional[int] = None,
    ) -> List[Dict]:
        """Greedily balance RRF relevance and page coverage under the prompt budget."""
        if not results or max_results <= 0 or max_chars <= 0:
            return []

        max_score = max((float(result.get("_rrf_score", 0.0)) for result in results), default=0.0)
        selected = []
        selected_pages = set()
        selected_sections = set()
        remaining_chars = max_chars
        remaining = list(enumerate(results))

        while remaining and len(selected) < max_results:
            best_position = None
            best_priority = None
            best_result = None

            for position, (source_index, result) in enumerate(remaining):
                text = truncate_context(result.get("text"), AI_CONTEXT_RESULT_MAX_CHARS)
                header = self._format_search_result_header(result, len(selected) + 1)
                separator_chars = len("\n\n---\n\n") if selected else 0
                cost = len(header) + 1 + len(text) + separator_chars
                if cost > remaining_chars:
                    continue

                score = float(result.get("_rrf_score", 0.0))
                relevance = score / max_score if max_score > 0 else 1.0 / (source_index + 1)
                page = result.get("page")
                section = (result.get("chapter"), result.get("section"))
                page_bonus = AI_CONTEXT_PAGE_WEIGHT if page is not None and page not in selected_pages else 0.0
                section_bonus = (
                    AI_CONTEXT_SECTION_WEIGHT
                    if section[1] is not None and section not in selected_sections
                    else 0.0
                )
                priority = (
                    page == preferred_page if preferred_page is not None else False,
                    (relevance + page_bonus + section_bonus) / max(cost, 1),
                    relevance,
                    -source_index,
                )
                if best_priority is None or priority > best_priority:
                    best_position = position
                    best_priority = priority
                    best_result = (result, text, cost, page, section)

            if best_position is None:
                break

            result, text, cost, page, section = best_result
            selected_item = dict(result)
            selected_item["text"] = text
            selected.append(selected_item)
            remaining_chars -= cost
            if page is not None:
                selected_pages.add(page)
            if section[1] is not None:
                selected_sections.add(section)
            remaining.pop(best_position)

        return sorted(
            selected,
            key=lambda result: (
                preferred_page is None or result.get("page") != preferred_page,
                -float(result.get("_rrf_score", 0.0)),
                result.get("_first_seen", 0),
            ),
        )

    def _format_search_results(self, results: List[Dict], max_results: int = 5) -> str:
        if not results:
            return "Информация не найдена."

        formatted = []
        for index, result in enumerate(results[:max_results], start=1):
            header = self._format_search_result_header(result, index)
            formatted.append(f"{header}\n{result['text'][:AI_CONTEXT_RESULT_MAX_CHARS]}")

        return "\n\n---\n\n".join(formatted)

    def _render_grounded_answer(self, answer: str, context_results: List[Dict]) -> str:
        """Render citations only for sources actually supplied to the model."""
        references = _SOURCE_REFERENCE.findall(answer)
        page_references = list(_PAGE_REFERENCE.finditer(answer))
        if not references and not page_references:
            return ""

        # A citation-only response provides navigation but no answer.
        body = _SOURCE_REFERENCE.sub(" ", _PAGE_REFERENCE.sub(" ", answer))
        words = re.findall(r"[А-Яа-яЁёA-Za-z]{2,}", body.lower())
        citation_words = {
            "источник", "источники", "страница", "странице", "страницы", "глава",
            "главе", "раздел", "разделе", "см", "смотрите", "подробнее", "учебник",
            "учебнике", "указано", "описано", "приведено", "ответ", "вопрос",
        }
        if len([word for word in words if word not in citation_words]) < 3:
            return ""

        by_source = {}
        by_page = {}
        for index, result in enumerate(context_results, start=1):
            page = result.get("page")
            if page is None:
                continue
            citation = self._build_citation(result)
            by_source[str(index)] = citation
            by_page.setdefault(str(page), citation)

        if any(not by_source.get(reference) for reference in references):
            return ""
        if any(match["remainder"] or not by_page.get(match["page"]) for match in page_references):
            return ""

        answer = _PAGE_REFERENCE.sub(lambda match: by_page[match["page"]], answer)
        return _SOURCE_REFERENCE.sub(lambda match: f"({by_source[match.group(1)]})", answer)

    def _fallback_answer_from_results(
        self, results: List[Dict], question: str = ""
    ) -> str:
        """Summarize supporting sentences when Qwen cannot produce a grounded answer."""
        summary = extract_summary(question, results, self._build_citation)
        if summary:
            return summary

        stopwords = {
            "что", "такое", "как", "это", "этот", "эта", "эти", "для",
            "при", "над", "под", "или", "чтобы", "собой", "представляет",
        }

        def normalize_terms(text: str) -> set:
            tokens = re.findall(
                r"[a-zа-яё0-9]+", (text or "").lower().replace("ё", "е")
            )
            return {
                token[:5] if len(token) > 5 else token
                for token in tokens
                if len(token) > 2 and token not in stopwords
            }

        query_terms = normalize_terms(question)
        ranked = []
        for index, result in enumerate(results):
            searchable_text = " ".join(
                str(result.get(field) or "") for field in ("title", "text")
            )
            overlap = len(query_terms & normalize_terms(searchable_text))
            ranked.append(
                (
                    overlap,
                    float(result.get("_rrf_score", 0.0)),
                    -index,
                    result,
                )
            )

        citations = []
        best_overlap = max((item[0] for item in ranked), default=0)
        for overlap, _, _, result in sorted(ranked, reverse=True):
            if query_terms and overlap < best_overlap:
                continue
            citation = self._build_citation(result)
            if citation and citation not in citations:
                citations.append(citation)
            if len(citations) == 3:
                break

        if not citations:
            return "Не удалось сформировать связный ответ по учебнику. Попробуйте переформулировать вопрос."

        return (
            "Не удалось сформировать связный ответ по найденным фрагментам. "
            f"Проверьте подходящие страницы: {'; '.join(citations)}."
        )

    def _chapter_entries(self) -> List[Dict]:
        chapters = []
        seen = set()
        for entry in self.toc_entries:
            chapter_number = entry.get("chapter_number")
            if not chapter_number or chapter_number in seen:
                continue
            if entry["level"] > 2 and not entry["title"].lower().startswith("гл"):
                continue
            seen.add(chapter_number)
            chapters.append(entry)
        return chapters

    def _handle_navigation_query(self, question: str) -> Optional[str]:
        q = question.lower().strip()
        chapters = self._chapter_entries()

        if not chapters:
            return None

        if re.fullmatch(r"сколько\s+глав(?:\s+(?:в\s+)?учебнике)?[?!.]?", q):
            return f"В учебнике {len(chapters)} глав."

        if re.fullmatch(r"(?:открой|покажи)\s+(?:первую|1[ -]ю)\s+главу[?!.]?", q):
            first = chapters[0]
            return f"Первая глава начинается на стр. {first['page']}: {first['title']}."

        reference = requested_toc_reference(question)
        if reference:
            kind, number = reference
            if kind == "chapter":
                for entry in chapters:
                    if entry["chapter_number"] == number:
                        return f"Глава {number} начинается на стр. {entry['page']}: {entry['title']}."
            else:
                for entry in self.toc_entries:
                    if entry.get("section_number") == number:
                        return f"Раздел {number} начинается на стр. {entry['page']}: {entry['title']}."

        return None

    def _make_prompt(self, question: str, context: str, history: List) -> str:
        hist_lines = []
        for msg in history[-6:]:
            if isinstance(msg, HumanMessage):
                hist_lines.append(f"Пользователь: {msg.content}")
            elif isinstance(msg, AIMessage):
                hist_lines.append(f"Ассистент: {msg.content[:150]}")

        hist_text = "\n".join(hist_lines)
        history_block = f"ИСТОРИЯ ДИАЛОГА:\n{hist_text}\n\n" if hist_text else ""

        return f"""Ты — помощник по учебнику "Оборудование нефтегазопереработки, химических и нефтехимических производств".

ПРАВИЛА:
1. Отвечай только на основе предоставленного контекста.
2. После каждого ключевого утверждения поставь номер фрагмента из контекста в квадратных скобках, например [1]. Указывай только показанные номера фрагментов. Не пиши номера страниц, глав или ссылки самостоятельно.
3. Если информации недостаточно, скажи: "Информация не найдена в учебнике".
4. Не выдумывай факты и не используй внешние знания.
5. Отвечай кратко, ясно и на русском языке. В определении сохраняй тип среды и поглотителя как в источнике.
6. Формулируй ответ естественно, а не как набор OCR-фрагментов. Для определения дай 1–2 связных предложения; для принципа работы — короткие шаги с новой строки; для устройства — перечисли только подтверждённые узлы. Не добавляй заголовки, если вопрос простой. Не цитируй фрагменты дословно: объясняй своими словами и ставь ссылку [n] на источник.
7. Не используй заголовки разделов, номера страниц и подписи к рисункам как описание оборудования. Если контекст содержит только подпись или заголовок, опирайся на поясняющий текст из других фрагментов либо честно сообщи, что сведений недостаточно.

{history_block}КОНТЕКСТ ИЗ УЧЕБНИКА:
{context}

ВОПРОС: {question}

ОТВЕТ:"""

    async def _qwen_request(self, prompt: str) -> str:
        try:
            return await asyncio.wait_for(
                complete_chat(prompt),
                timeout=QWEN_API_TIMEOUT_SECONDS + 1,
            )
        except asyncio.TimeoutError:
            logger.warning(
                "Qwen request exceeded %.1f seconds",
                QWEN_API_TIMEOUT_SECONDS + 1,
            )
            return ""

    async def ask(
        self, user_id: str, question: str, timings: Optional[Dict[str, float]] = None
    ) -> str:
        direct_answer = self._handle_navigation_query(question)
        if direct_answer:
            return direct_answer

        if not self.db:
            return "База знаний не загружена. Сначала пересоберите эмбеддинги учебника."

        history = self.user_histories.get(user_id, [])

        try:
            stage_started = time.perf_counter()
            search_results = self._search(question, k=10, timings=timings)
            if timings is not None:
                timings["search"] = (time.perf_counter() - stage_started) * 1000
            if not search_results:
                return "Информация по вашему вопросу не найдена в учебнике."

            stage_started = time.perf_counter()
            definition_source = self._definition_source(question, search_results)
            context_candidates = search_results
            preferred_page = None
            if definition_source:
                preferred_page = definition_source["page"]
                context_candidates = [definition_source] + [
                    result for result in search_results if result.get("page") != preferred_page
                ]
            context_results = self._select_context_results(
                context_candidates,
                max_results=AI_CONTEXT_MAX_RESULTS,
                max_chars=AI_CONTEXT_MAX_CHARS,
                preferred_page=preferred_page,
            )
            context = self._format_search_results(context_results, max_results=AI_CONTEXT_MAX_RESULTS)
            prompt = self._make_prompt(question, context, history)
            if timings is not None:
                timings["context"] = (time.perf_counter() - stage_started) * 1000
            stage_started = time.perf_counter()
            answer = await self._qwen_request(prompt)
            grounded_answer = self._render_grounded_answer(answer, context_results)
            if answer and context_results and not grounded_answer:
                retry_prompt = self._make_prompt(question, context, [])
                retry_prompt += "\nСформулируй связный ответ своими словами. Не копируй фрагменты дословно. В конце каждого ключевого утверждения поставь номер подтверждающего фрагмента в квадратных скобках, например [1]."
                remaining = QWEN_API_TIMEOUT_SECONDS + 1 - (time.perf_counter() - stage_started)
                if remaining > 0:
                    try:
                        answer = await asyncio.wait_for(self._qwen_request(retry_prompt), timeout=remaining)
                    except asyncio.TimeoutError:
                        logger.info("Qwen retry exhausted the generation time budget")
                        answer = ""
                    grounded_answer = self._render_grounded_answer(answer, context_results)
            if timings is not None:
                timings["generation"] = (time.perf_counter() - stage_started) * 1000

            answer = grounded_answer or self._fallback_answer_from_results(
                context_results or search_results,
                question=question,
            )

            history = self.user_histories.pop(user_id, history)
            history.extend((HumanMessage(content=question), AIMessage(content=answer)))
            self.user_histories[user_id] = history[-50:]
            if len(self.user_histories) > AI_HISTORY_MAX_USERS:
                self.user_histories.popitem(last=False)

            return answer
        except Exception as exc:
            logger.error("AI chat failed (%s)", type(exc).__name__)
            return "Не удалось обработать вопрос. Попробуйте позже."

    def get_user_history(self, user_id: str) -> list:
        history = self.user_histories.get(user_id, [])
        result = []
        for index in range(0, len(history), 2):
            if index + 1 < len(history):
                result.append(
                    {
                        "question": history[index].content,
                        "answer": history[index + 1].content,
                        "time": datetime.now().isoformat(),
                    }
                )
        return result

    def get_status(self) -> dict:
        now = time.monotonic()
        with self._status_cache_lock:
            if self._status_cache is not None and now < self._status_cache_expires_at:
                return self._status_cache.copy()

            self._status_cache = {
                "chroma_loaded": self.db is not None,
                "ai_provider": QWEN_MODEL,
                "provider_configured": bool(QWEN_API_KEY),
                "chroma_path": self.chroma_dir,
                "chroma_exists": os.path.exists(self.chroma_dir),
                "vectors_count": self.db._collection.count() if self.db else 0,
                "toc_entries": len(self.toc_entries),
            }
            self._status_cache_expires_at = now + 30
            return self._status_cache.copy()


class _LazyAIChatService:
    """Compatibility proxy; importing Django views never initializes the model."""

    def __init__(self):
        self._instance = None
        self._lock = threading.Lock()

    def __getattr__(self, name):
        if self._instance is None:
            with self._lock:
                if self._instance is None:
                    self._instance = AIChatService()
        return getattr(self._instance, name)


ai_chat_service = _LazyAIChatService()


