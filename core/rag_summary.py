"""Conservative extractive summaries for use when answer generation is unavailable."""
import re

_WORD = re.compile(r"[a-zа-яё0-9]+", re.IGNORECASE)
_INTENT = frozenset(
    "что такое как это представляет собой дай дайте определение принцип работы "
    "работает работают устройство расскажи объясни опиши где для зачем чем".split()
)
_CAPTION = re.compile(
    r"^(?:рис(?:унок)?\.?|табл(?:ица)?\.?|схема\s+(?:процесса|устройства)|"
    r"продолжение\s+таблицы)\b|(?:показан[аоы]?|представлен[аоы]?)\s+на\s+рис\.",
    re.IGNORECASE,
)
_DEFINITION = re.compile(
    r"представля[ею]т\s+собой|предназначен|называется|служит\s+для|"
    r"аппарат(?:ом)?\s+для|позволя[ею]т|содержит", re.IGNORECASE
)


def _terms(text):
    words = _WORD.findall((text or "").lower().replace("ё", "е"))
    return {word[:7] if len(word) > 7 else word for word in words if len(word) >= 3 and word not in _INTENT}


def _sentences(text, title):
    text = re.sub(r"\[(?:СТР|ГЛ|РЗД|ПДР):[\d.]+\]", " ", text or "")
    text = re.sub(r"(?<=[а-яё])-\s*\n\s*(?=[а-яё])", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=[а-яё])\s+-\s+(?=[а-яё])", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^[<\s]*\d{1,4}\s+", "", text)
    if title:
        text = re.sub(r"^(?:\d+(?:\.\d+)*\.?\s+)?(?i:" + re.escape(title.strip()) + r")\s+(?=[A-ZА-ЯЁ])", "", text)
    # PDF extraction sometimes omits sentence punctuation or joins adjacent words.
    parts = re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z])|(?<=[а-яё])\s*(?=[А-ЯЁ][а-яё]{2,}\b)", text)
    for position, part in enumerate(parts):
        sentence = part.strip(" <>")
        words = _WORD.findall(sentence)
        if not (5 <= len(words) and 25 <= len(sentence) <= 320):
            continue
        if not re.match(r"[А-ЯЁA-Z]", sentence) or _CAPTION.search(sentence):
            continue
        if sum(char.isalpha() for char in sentence) < 20:
            continue
        if not sentence.endswith((".", "!", "?")):
            if position == len(parts) - 1:
                continue
            sentence += "."
        yield sentence


def extract_summary(question, results, citation_for):
    """Select complete source sentences; return no summary without query evidence."""
    query = _terms(question)
    if not query:
        return ""
    definition = bool(re.match(r"^(?:что такое|что представляет собой|дай определение)", question.strip(), re.IGNORECASE))
    candidates = []
    for index, result in enumerate(results):
        if not result.get("page"):
            continue
        citation = citation_for(result)
        if not citation:
            continue
        title_terms = _terms(result.get("title", ""))
        for position, sentence in enumerate(_sentences(result.get("text", ""), result.get("title", ""))):
            terms = _terms(sentence)
            overlap = len(query & terms)
            if not overlap:
                continue
            opening_words = _WORD.findall(sentence.lower().replace("ё", "е"))[:4]
            direct_subject = bool(definition and any(_terms(word) & query for word in opening_words))
            definition_marker = bool(definition and _DEFINITION.search(sentence))
            score = (direct_subject and definition_marker, overlap / len(query),
                     direct_subject, definition_marker, len(query & title_terms), -index, -position)
            candidates.append((score, index, position, sentence, citation))
    if not candidates:
        return ""
    candidates.sort(key=lambda item: item[0], reverse=True)
    _, source_index, first_position, first, citation = candidates[0]
    selected = [(first_position, first)]
    for _, index, position, sentence, _ in ([] if definition else candidates[1:]):
        if index != source_index or abs(position - first_position) != 1:
            continue
        if len(first) + len(sentence) <= 420 and sentence not in first:
            selected.append((position, sentence))
            break
    return " ".join(sentence for _, sentence in sorted(selected)) + f" ({citation})."
