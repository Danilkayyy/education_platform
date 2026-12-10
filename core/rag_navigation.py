"""Recognize complete textbook navigation commands before scheduling AI work."""
import re
from typing import Optional


_COMMAND = re.compile(
    r"(?:(?:открой|открыть|покажи|показать|перейди(?:\s+к)?|перейти(?:\s+к)?)\s+)?"
    r"(?:(?:страниц[аеуы]|стр\.?|page)\s*(?:номер\s*)?)?"
    r"[№#]?\s*(\d{1,5})[.!]?",
    re.IGNORECASE,
)


def requested_page_number(question: str) -> Optional[int]:
    match = _COMMAND.fullmatch(question.strip())
    return int(match.group(1)) if match else None
