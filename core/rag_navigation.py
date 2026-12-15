"""Recognize complete textbook navigation commands before scheduling AI work."""
import re
from typing import Optional


_COMMAND = re.compile(
    r"(?:(?:открой|открыть|покажи|показать|перейди(?:\s+(?:к|на))?|перейти(?:\s+(?:к|на))?)\s+)?"
    r"(?:(?:на\s+)?(?:страниц[аеуы]|стр\.?|page)\s*(?:номер\s*)?)?"
    r"[№#]?\s*(\d{1,5})(?:\s+страниц[ау])?[.!]?",
    re.IGNORECASE,
)


def requested_page_number(question: str) -> Optional[int]:
    match = _COMMAND.fullmatch(question.strip())
    return int(match.group(1)) if match else None


_TOC_REFERENCE = re.compile(
    r"(?:(?:открой|открыть|покажи|показать|найди|найти|"
    r"где(?:\s+(?:начинается|находится))?)\s+)?"
    r"(?:(?P<chapter>глав[ауы])\s+(?P<chapter_number>\d{1,3})|"
    r"(?:(?:раздел|параграф|§)\s*)?(?P<section_number>\d{1,3}\.\d{1,3}(?:\.\d{1,3})?))"
    r"[.!?]?", re.IGNORECASE,
)


def requested_toc_reference(question: str):
    # Only complete commands bypass the retrieval pipeline.
    match = _TOC_REFERENCE.fullmatch(question.strip())
    if not match:
        return None
    if match["chapter_number"]:
        return "chapter", match["chapter_number"]
    return "section", match["section_number"]
