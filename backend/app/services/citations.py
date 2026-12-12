from __future__ import annotations

import re
from dataclasses import dataclass, field

from .hybrid_search import Evidence
from .text_utils import content_tokens, match_keys, tokenize

_INTERNAL_REF = re.compile(r"(?<!WEB )\[(\d{1,2})\]")
_WEB_REF = re.compile(r"\[WEB (\d{1,2})\]")


@dataclass
class CitationValidation:
    internal_ids: list[int] = field(default_factory=list)
    web_ids: list[int] = field(default_factory=list)
    invalid_ids: list[int] = field(default_factory=list)
    precision: float = 0.0
    cited_sentences: int = 0
    supported_sentences: int = 0


def _sentence_overlap(sentence: str, evidence_text: str) -> float:
    sentence_keys = match_keys(content_tokens(sentence))
    if not sentence_keys:
        return 0.0
    evidence_keys = match_keys(tokenize(evidence_text))
    if not evidence_keys:
        return 0.0
    return len(sentence_keys & evidence_keys) / len(sentence_keys)


def validate_citations(
    answer: str, evidence: list[Evidence], web_count: int = 0
) -> CitationValidation:
    """Check that every [n] refers to supplied evidence and is supported by it."""
    result = CitationValidation()
    if not answer:
        return result

    for match in _INTERNAL_REF.finditer(answer):
        identifier = int(match.group(1))
        if identifier not in result.internal_ids:
            result.internal_ids.append(identifier)
        if identifier < 1 or identifier > len(evidence):
            result.invalid_ids.append(identifier)
    for match in _WEB_REF.finditer(answer):
        identifier = int(match.group(1))
        if identifier not in result.web_ids:
            result.web_ids.append(identifier)
        if identifier < 1 or identifier > web_count:
            result.invalid_ids.append(identifier)

    sentences = re.split(r"(?<=[.!?])\s+", answer)
    for sentence in sentences:
        refs = [int(m.group(1)) for m in _INTERNAL_REF.finditer(sentence)]
        if not refs:
            continue
        result.cited_sentences += 1
        supported = False
        for identifier in refs:
            if 1 <= identifier <= len(evidence):
                if _sentence_overlap(sentence, evidence[identifier - 1].text) >= 0.30:
                    supported = True
                    break
        if supported:
            result.supported_sentences += 1

    if result.cited_sentences:
        result.precision = round(result.supported_sentences / result.cited_sentences, 4)
    return result
