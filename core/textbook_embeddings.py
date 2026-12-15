import hashlib
import json
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import fitz
from django.conf import settings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_huggingface import HuggingFaceEmbeddings
from pypdf import PdfReader

from .rag_index import publish_index, resolve_index


DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-base"
PASSAGE_PREFIX = "passage: "
QUERY_PREFIX = "query: "

IPA_TO_CYRILLIC = {
    570: "А",
    571: "Б",
    572: "В",
    573: "Г",
    574: "Д",
    575: "Е",
    576: "Ж",
    577: "З",
    578: "И",
    579: "Й",
    580: "К",
    581: "Л",
    582: "М",
    583: "Н",
    584: "О",
    585: "П",
    586: "Р",
    587: "С",
    588: "Т",
    589: "У",
    590: "Ф",
    591: "Х",
    592: "Ц",
    593: "Ч",
    594: "Ш",
    595: "Щ",
    596: "Ъ",
    597: "Ы",
    598: "Ь",
    599: "Э",
    600: "Ю",
    601: "Я",
    602: "а",
    603: "б",
    604: "в",
    605: "г",
    606: "д",
    607: "е",
    608: "ж",
    609: "з",
    610: "и",
    611: "й",
    612: "к",
    613: "л",
    614: "м",
    615: "н",
    616: "о",
    617: "п",
    618: "р",
    619: "с",
    620: "т",
    621: "у",
    622: "ф",
    623: "х",
    624: "ц",
    625: "ч",
    626: "ш",
    627: "щ",
    628: "ъ",
    629: "ы",
    630: "ь",
    631: "э",
    632: "ю",
    633: "я",
}

LATIN_TO_CYRILLIC_LOOKALIKES = str.maketrans(
    {
        "A": "А",
        "B": "В",
        "C": "С",
        "E": "Е",
        "H": "Н",
        "K": "К",
        "M": "М",
        "O": "О",
        "P": "Р",
        "T": "Т",
        "X": "Х",
        "Y": "У",
        "a": "а",
        "c": "с",
        "e": "е",
        "o": "о",
        "p": "р",
        "x": "х",
        "y": "у",
        "k": "к",
        "m": "м",
        "t": "т",
        "h": "н",
    }
)


@dataclass
class ParsedPage:
    page_number: int
    text: str
    chapter: Optional[str]
    section: Optional[str]
    subsection: Optional[str]
    title: Optional[str]


def get_default_pdf_path() -> Path:
    return Path(settings.MEDIA_ROOT) / "textbook" / "base.pdf"


def get_default_chroma_dir() -> Path:
    return Path(settings.BASE_DIR) / "core" / "chroma_db"


def get_default_toc_metadata_path() -> Path:
    return get_default_chroma_dir() / "toc_metadata.json"


def _normalize_lookalikes(text: str) -> str:
    # Repair mixed-script OCR words while preserving Latin technical symbols,
    # material grades, units and model identifiers.
    def normalize(match):
        word = match.group(0)
        if re.search(r'[А-Яа-яЁё]', word) and re.search(r'[A-Za-z]', word):
            return word.translate(LATIN_TO_CYRILLIC_LOOKALIKES)
        return word

    return re.sub(r'[A-Za-zА-Яа-яЁё0-9_]+', normalize, text)


def _try_decode_cp1251_mojibake(text: str) -> str:
    mojibake_chars = sum(1 for ch in text if 192 <= ord(ch) <= 255)
    if mojibake_chars < max(4, len(text) // 8):
        return text
    try:
        decoded = text.encode("latin1", errors="ignore").decode("cp1251", errors="ignore")
        return decoded or text
    except Exception:
        return text


def _decode_mojibake_segments(text: str) -> str:
    def repl(match: re.Match) -> str:
        segment = match.group(0)
        try:
            return segment.encode("latin1", errors="ignore").decode("cp1251", errors="ignore")
        except Exception:
            return segment

    return re.sub(r"[À-ÿ]{3,}", repl, text)


def _fix_ipa_text(text: str) -> str:
    chars = []
    for ch in text:
        code = ord(ch)
        if code in IPA_TO_CYRILLIC:
            chars.append(IPA_TO_CYRILLIC[code])
        elif code < 32 and ch not in "\n\t":
            chars.append(" ")
        else:
            chars.append(ch)
    return "".join(chars)


def _join_spaced_cyrillic_letters(text: str) -> str:
    pattern = re.compile(r"(?<!\S)([А-Яа-яЁё])(?:\s+([А-Яа-яЁё])){2,}(?!\S)")

    def repl(match: re.Match) -> str:
        return re.sub(r"\s+", "", match.group(0))

    previous = None
    while previous != text:
        previous = text
        text = pattern.sub(repl, text)
    return text


def _clean_text(text: str) -> str:
    text = _try_decode_cp1251_mojibake(text)
    text = _decode_mojibake_segments(text)
    text = _fix_ipa_text(text)
    text = _normalize_lookalikes(text)
    text = re.sub(r"[\x03\x0f\x10\x11\x14\x1a\x1b\x1d\x1e]", "", text)
    text = text.replace("\x00", " ")
    text = text.replace("\u00ad", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = _join_spaced_cyrillic_letters(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _normalize_line(line: str) -> str:
    line = _clean_text(line)
    return re.sub(r"\s+", " ", line).strip(" -\t")


def _extract_heading_candidates(lines: Iterable[str]) -> List[str]:
    candidates: List[str] = []
    for raw_line in lines:
        line = _normalize_line(raw_line)
        if len(line) < 4:
            continue
        if re.match(r"^\d+(\.\d+){0,3}\.?\s+\S+", line):
            candidates.append(line)
            continue
        if len(line) <= 140 and line.upper() == line and re.search(r"[А-ЯA-Z]", line):
            candidates.append(line)
    return candidates


def _pick_best_title(lines: List[str]) -> Optional[str]:
    numbered = [line for line in _extract_heading_candidates(lines) if re.match(r"^\d+(\.\d+){0,3}\.?\s+\S+", line)]
    if numbered:
        return numbered[0]
    candidates = _extract_heading_candidates(lines)
    return candidates[0] if candidates else None


def _extract_structure(title: Optional[str]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    if not title:
        return None, None, None

    numbered = re.match(r"^(?P<num>\d+(?:\.\d+){0,3})\.?\s+(?P<name>.+)$", title)
    if not numbered:
        chapter_match = re.search(r"гл\w*\s+(\d+)", title.lower())
        if chapter_match:
            return chapter_match.group(1), None, None
        return None, None, None

    number = numbered.group("num")
    depth = number.count(".")
    if depth == 0:
        return number, None, None
    if depth == 1:
        return number.split(".")[0], number, None

    parts = number.split(".")
    chapter = parts[0]
    section = ".".join(parts[:2])
    return chapter, section, number


def _load_pdf_toc(pdf_path: Path) -> List[Dict[str, Any]]:
    pdf = fitz.open(pdf_path)
    try:
        raw_toc = pdf.get_toc(simple=False)
    finally:
        pdf.close()

    entries: List[Dict[str, Any]] = []
    for item in raw_toc:
        if len(item) < 3:
            continue
        level, title, page = item[0], _clean_text(item[1] or ""), item[2]
        if page is None or page < 1:
            continue
        chapter, section, subsection = _extract_structure(title)
        entries.append(
            {
                "level": level,
                "title": title,
                "page": page,
                "chapter": chapter,
                "section": section,
                "subsection": subsection,
            }
        )
    return entries


def parse_pdf(pdf_path: Path) -> Tuple[List[ParsedPage], Dict[str, Any]]:
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    reader = PdfReader(str(pdf_path))
    toc_entries = _load_pdf_toc(pdf_path)

    pages: List[ParsedPage] = []
    toc_metadata: Dict[str, Any] = {
        "chapters": {},
        "sections": {},
        "page_to_chapter": {},
        "page_to_section": {},
    }

    current_chapter: Optional[str] = None
    current_section: Optional[str] = None
    current_subsection: Optional[str] = None

    toc_by_page: Dict[int, List[Dict[str, Any]]] = {}
    for entry in toc_entries:
        toc_by_page.setdefault(entry["page"], []).append(entry)
        if entry["chapter"]:
            toc_metadata["chapters"].setdefault(entry["chapter"], {"title": entry["title"], "page": entry["page"]})
        if entry["section"]:
            toc_metadata["sections"].setdefault(entry["section"], {"title": entry["title"], "page": entry["page"]})

    for index, page in enumerate(reader.pages):
        page_number = index + 1
        raw_text = page.extract_text() or ""
        text = _clean_text(raw_text)
        lines = [line for line in text.splitlines() if _normalize_line(line)]

        page_toc_entries = toc_by_page.get(page_number, [])
        title = page_toc_entries[0]["title"] if page_toc_entries else _pick_best_title(lines[:12])

        chapter = None
        section = None
        subsection = None
        for entry in page_toc_entries:
            if entry["chapter"]:
                chapter = entry["chapter"]
            if entry["section"]:
                section = entry["section"]
            if entry["subsection"]:
                subsection = entry["subsection"]

        if not chapter and not section and not subsection:
            chapter, section, subsection = _extract_structure(title)

        if chapter and chapter != current_chapter:
            current_chapter = chapter
            current_section = None
            current_subsection = None
        if section and section != current_section:
            current_section = section
            current_subsection = None
        if subsection:
            current_subsection = subsection

        parsed_page = ParsedPage(
            page_number=page_number,
            text=text,
            chapter=chapter or current_chapter,
            section=section or current_section,
            subsection=subsection or current_subsection,
            title=title,
        )
        pages.append(parsed_page)

        if parsed_page.chapter:
            toc_metadata["page_to_chapter"][str(page_number)] = parsed_page.chapter
        if parsed_page.section:
            toc_metadata["page_to_section"][str(page_number)] = parsed_page.section

    return pages, toc_metadata


def _split_paragraphs(text: str) -> List[str]:
    blocks = [_clean_text(block) for block in re.split(r"\n\s*\n", text)]
    return [block for block in blocks if block]


def validate_chunk_settings(chunk_size: int, chunk_overlap: int) -> None:
    if chunk_size <= 0 or chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("Chunk size must be positive and overlap must be in [0, chunk size).")


def _chunk_paragraphs(paragraphs: List[str], chunk_size: int, chunk_overlap: int) -> List[str]:
    validate_chunk_settings(chunk_size, chunk_overlap)
    chunks: List[str] = []
    current = ""

    for paragraph in paragraphs:
        candidate = paragraph if not current else f"{current}\n\n{paragraph}"
        if len(candidate) <= chunk_size:
            current = candidate
            continue

        if current:
            chunks.append(current)

        if len(paragraph) <= chunk_size:
            current = paragraph
            continue

        start = 0
        while start < len(paragraph):
            end = min(start + chunk_size, len(paragraph))
            if end < len(paragraph):
                boundary = paragraph.rfind(' ', start, end + 1)
                if boundary > start + chunk_size // 2:
                    end = boundary
            piece = paragraph[start:end].strip()
            if piece:
                chunks.append(piece)
            if end == len(paragraph):
                break
            next_start = max(start + 1, end - chunk_overlap)
            if next_start > 0 and not paragraph[next_start - 1].isspace():
                boundary = paragraph.find(' ', next_start, end)
                if boundary != -1:
                    next_start = boundary + 1
            start = next_start
        current = ""

    if current:
        chunks.append(current)

    return chunks


def build_documents(
    pages: List[ParsedPage],
    source_path: Path,
    chunk_size: int = 1200,
    chunk_overlap: int = 200,
) -> List[Document]:
    documents: List[Document] = []

    for parsed_page in pages:
        paragraphs = _split_paragraphs(parsed_page.text)
        if not paragraphs:
            continue

        for chunk_index, chunk in enumerate(_chunk_paragraphs(paragraphs, chunk_size, chunk_overlap)):
            metadata = {
                "source": str(source_path),
                "page": parsed_page.page_number,
                "chapter": parsed_page.chapter,
                "section": parsed_page.section,
                "subsection": parsed_page.subsection,
                "title": parsed_page.title,
                "chunk_index": chunk_index,
            }
            documents.append(Document(page_content=chunk, metadata=metadata))

    return documents


class E5Embeddings(Embeddings):
    """Apply the distinct E5 prefixes required for document and query vectors."""

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL):
        self._encoder = HuggingFaceEmbeddings(
            model_name=model_name,
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )

    @staticmethod
    def _with_prefix(text: str, prefix: str) -> str:
        text = (text or "").strip()
        return text if text.startswith(prefix) else prefix + text

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return self._encoder.embed_documents(
            [self._with_prefix(text, PASSAGE_PREFIX) for text in texts]
        )

    def embed_query(self, text: str) -> List[float]:
        return self._encoder.embed_query(self._with_prefix(text, QUERY_PREFIX))

    def embed_queries(self, texts: List[str]) -> List[List[float]]:
        """Batch query encoding for evaluation and vector stores that support it."""
        return self._encoder.embed_documents(
            [self._with_prefix(text, QUERY_PREFIX) for text in texts]
        )


def _get_embeddings(model_name: str = DEFAULT_EMBEDDING_MODEL) -> E5Embeddings:
    return E5Embeddings(model_name=model_name)


def source_fingerprint(path: Path) -> str:
    """Return a content hash for the PDF used to build an index."""
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def rebuild_chroma(
    documents: List[Document],
    persist_directory: Path,
    model_name: str = DEFAULT_EMBEDDING_MODEL,
    collection_name: str = "textbook",
    provenance: Optional[Dict[str, Any]] = None,
    toc_metadata: Optional[Dict[str, Any]] = None,
) -> int:
    root = Path(persist_directory)
    generation = uuid.uuid4().hex
    directory = root / "generations" / generation
    directory.mkdir(parents=True, exist_ok=False)
    published = False
    try:
        db = Chroma.from_documents(
            documents=documents,
            embedding=_get_embeddings(model_name),
            persist_directory=str(directory),
            collection_name=collection_name,
        )
        vector_count = db._collection.count()
        if vector_count != len(documents) or vector_count == 0:
            raise RuntimeError(
                f"The staging index contains {vector_count} vectors for {len(documents)} chunks"
            )
        if toc_metadata is not None:
            save_toc_metadata(toc_metadata, directory / "toc_metadata.json")
        (directory / "rag_manifest.json").write_text(
            json.dumps(
                {
                    "embedding_model": model_name,
                    "document_prefix": PASSAGE_PREFIX,
                    "query_prefix": QUERY_PREFIX,
                    "collection": collection_name,
                    "vectors": vector_count,
                    "provenance": provenance or {},
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        del db
        publish_index(root, generation)
        published = True
        return vector_count
    finally:
        if not published:
            shutil.rmtree(directory, ignore_errors=True)


def save_toc_metadata(toc_metadata: Dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(toc_metadata, ensure_ascii=False, indent=2), encoding="utf-8")


def build_textbook_embeddings(
    pdf_path: Optional[Path] = None,
    chroma_dir: Optional[Path] = None,
    toc_metadata_path: Optional[Path] = None,
    chunk_size: int = 1200,
    chunk_overlap: int = 200,
    model_name: str = DEFAULT_EMBEDDING_MODEL,
) -> Dict[str, Any]:
    validate_chunk_settings(chunk_size, chunk_overlap)
    pdf_path = pdf_path or get_default_pdf_path()
    chroma_dir = chroma_dir or get_default_chroma_dir()
    requested_toc_path = toc_metadata_path

    before = pdf_path.stat()
    fingerprint = source_fingerprint(pdf_path)
    pages, toc_metadata = parse_pdf(pdf_path)
    after = pdf_path.stat()
    if (before.st_mtime_ns, before.st_size, before.st_ino) != (after.st_mtime_ns, after.st_size, after.st_ino):
        raise RuntimeError("The source PDF changed during parsing; retry the index build")
    documents = build_documents(pages, source_path=pdf_path, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    vector_count = rebuild_chroma(
        documents, persist_directory=chroma_dir, model_name=model_name,
        provenance={"pdf_sha256": fingerprint, "pages": len(pages),
                    "chunk_size": chunk_size, "chunk_overlap": chunk_overlap},
        toc_metadata=toc_metadata,
    )
    generation_dir, _ = resolve_index(chroma_dir)
    toc_metadata_path = generation_dir / 'toc_metadata.json'
    if requested_toc_path is not None:
        save_toc_metadata(toc_metadata, requested_toc_path)
        toc_metadata_path = requested_toc_path

    return {
        "pdf_path": str(pdf_path),
        "pages": len(pages),
        "chunks": len(documents),
        "vectors": vector_count,
        "chroma_dir": str(chroma_dir),
        "toc_metadata_path": str(toc_metadata_path),
    }
