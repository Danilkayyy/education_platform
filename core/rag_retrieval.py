"""Lightweight lexical retrieval helpers for the textbook RAG pipeline."""

import hashlib
import math
import logging
import re
from functools import lru_cache
from threading import local

import snowballstemmer
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Optional


logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-zа-яё0-9]+(?:[./-][a-zа-яё0-9]+)*", re.IGNORECASE)
_STANDARD_CODE_RE = re.compile(r"^\d+(?:\.\d+)+(?:-\d{2,4})?$")
_STEMMER_LOCAL = local()


@lru_cache(maxsize=32768)
def _stem_russian(token: str) -> str:
    stemmer = getattr(_STEMMER_LOCAL, "stemmer", None)
    if stemmer is None:
        stemmer = snowballstemmer.stemmer("russian")
        _STEMMER_LOCAL.stemmer = stemmer
    return stemmer.stemWord(token)
_STOPWORDS = frozenset(
    "в во на с со к ко у о об от до по из за для при про под над и а но или да что "
    "как это этот эта эти тот та те он она они мы вы я ты его ее их мне вам нас "
    "был была было были быть есть можно нужно такой такая такие которые который "
    "какие какой какая каких между через после перед также где когда ли же бы"
    .split()
)


def document_key(text: str, metadata: Optional[Dict] = None) -> str:
    """Return the same stable identity for a Chroma and a lexical-search result."""
    metadata = metadata or {}
    chunk_index = metadata.get("chunk_index")
    if chunk_index is not None:
        parts = (
            metadata.get("page"),
            metadata.get("chapter"),
            metadata.get("section"),
            chunk_index,
        )
        return "index:" + "|".join(_stable_part(value) for value in parts)
    digest = hashlib.sha256((text or "").encode("utf-8")).hexdigest()
    return "content:" + digest


def _stable_part(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "" if value is None else str(value)


def _tokens(text: str) -> List[str]:
    normalized = (text or "").lower().replace("ё", "е")
    tokens = []
    for token in _TOKEN_RE.findall(normalized):
        if len(token) <= 1 or token in _STOPWORDS:
            continue
        # Snowball conflates Russian inflections in the lexical branch, while
        # alphanumeric designations, formulas, and standards keep their exact
        # spelling for precise technical lookup.
        if re.search(r"[а-я]", token) and not re.search(r"[0-9./-]", token):
            token = _stem_russian(token)
        if len(token) > 1:
            tokens.append(token)
        # Standards often appear with a revision year in the PDF, while a
        # reader searches by the stable base number. Index both forms so a
        # query for ГОСТ 12.2.003 can match ГОСТ 12.2.003-91.
        if _STANDARD_CODE_RE.fullmatch(token) and "-" in token:
            tokens.append(token.rsplit("-", 1)[0])
    return tokens


class BM25Index:
    """In-memory BM25 index sized for the textbook corpus (a few thousand chunks)."""

    def __init__(self, documents: Iterable[Dict], k1: float = 1.5, b: float = 0.75):
        if isinstance(k1, bool) or not isinstance(k1, (int, float)) or not math.isfinite(k1) or k1 <= 0:
            raise ValueError('BM25 k1 must be a finite positive number')
        if isinstance(b, bool) or not isinstance(b, (int, float)) or not math.isfinite(b) or not 0 <= b <= 1:
            raise ValueError('BM25 b must be finite and between zero and one')
        self.k1 = float(k1)
        self.b = float(b)
        self.documents = {}
        self.postings = defaultdict(list)
        self.document_frequencies = Counter()
        self.lengths = []

        for document in documents:
            text = document.get("text") or ""
            metadata = document.get("metadata") or {}
            # Headings and section identifiers help exact-topic queries without
            # changing the source text sent to the language model.
            heading = " ".join(
                str(metadata.get(field) or "")
                for field in ("title", "chapter", "section", "subsection")
            )
            key = document.get("key") or document_key(text, metadata)
            if key in self.documents:
                if self.documents[key]["text"] != text:
                    logger.warning("Conflicting BM25 document identity: %s", key)
                continue
            terms = _tokens(f"{text} {heading}")
            frequencies = Counter(terms)
            index = len(self.lengths)
            self.documents[key] = {
                "key": key,
                "text": text,
                "metadata": metadata,
            }
            self.lengths.append(len(terms))
            for term, frequency in frequencies.items():
                self.document_frequencies[term] += 1
                self.postings[term].append((index, frequency, key))

        self.count = len(self.lengths)
        self.average_length = sum(self.lengths) / max(self.count, 1)

    @classmethod
    def from_collection(cls, collection) -> "BM25Index":
        return cls.from_payload(collection.get(include=["documents", "metadatas"]))

    @classmethod
    def from_payload(cls, payload: Dict) -> "BM25Index":
        documents = []
        for key, text, metadata in zip(
            payload.get("ids", []),
            payload.get("documents", []),
            payload.get("metadatas", []),
            strict=True,
        ):
            text = text or ""
            metadata = metadata or {}
            documents.append(
                {
                    "key": document_key(text, metadata),
                    "text": text,
                    "metadata": metadata,
                }
            )
        return cls(documents)

    def search(self, query: str, k: int = 50) -> List[Dict]:
        if not self.count or k <= 0:
            return []

        scores = defaultdict(float)
        for term in _tokens(query):
            frequency = self.document_frequencies.get(term, 0)
            if not frequency:
                continue
            inverse_document_frequency = math.log(
                1.0 + (self.count - frequency + 0.5) / (frequency + 0.5)
            )
            for index, term_frequency, key in self.postings[term]:
                length_normalizer = 1.0 - self.b + self.b * self.lengths[index] / max(
                    self.average_length, 1.0
                )
                denominator = term_frequency + self.k1 * length_normalizer
                scores[key] += (
                    inverse_document_frequency
                    * term_frequency
                    * (self.k1 + 1.0)
                    / denominator
                )

        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:k]
        return [
            {**self.documents[key], "score": score}
            for key, score in ranked
        ]
