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
