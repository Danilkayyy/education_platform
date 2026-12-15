"""Limit retrieved text without routinely cutting sentences in half."""
import re

_SENTENCE_END = re.compile(r"[.!?](?=\s+[А-ЯЁA-Z])")


def truncate_context(text: str, limit: int) -> str:
    text = (text or "").strip()
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    prefix = text[:limit]
    boundaries = [match.end() for match in _SENTENCE_END.finditer(prefix)]
    if boundaries and boundaries[-1] >= limit * 0.6:
        return prefix[:boundaries[-1]].rstrip()
    boundary = prefix.rfind(" ")
    if boundary >= limit * 0.6:
        return prefix[:boundary].rstrip()
    return prefix.rstrip()
