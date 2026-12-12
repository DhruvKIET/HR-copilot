"""Small, dependency-free text utilities shared by retrieval and scoring.

The tokenizer is deliberately simple and deterministic: the demo must produce
identical results on every machine, which rules out anything that depends on
random hashing or heavyweight NLP downloads.
"""

from __future__ import annotations

import re
import unicodedata

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9'&./-]*")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n{1,}")

STOPWORDS: frozenset[str] = frozenset(
    """a an and are as at be been being but by can could did do does doing for from had has have
    having he her here hers herself him himself his how i if in into is it its itself just me more
    most my myself no nor not of off on once only or other our ours ourselves out over own same she
    should so some such than that the their theirs them themselves then there these they this those
    through to too under until up very was we were what when where which while who whom why will with
    would you your yours yourself yourselves am also any about above after again against all because
    before below between both during each few further few s t don now get got please tell know want
    need may might must shall upon via etc eg ie""".split()
)

# Words that are useful for intent classification but carry little retrieval signal.
LOW_SIGNAL = frozenset(
    """policy policies company employee employees hr question questions info information work working
    day days year years month months time amount many much long limit limits maximum minimum total
    number allowed require required apply application get gets give""".split()
)


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text: str) -> list[str]:
    tokens = _WORD_RE.findall(normalize_text(text).lower())
    cleaned = []
    for token in tokens:
        token = token.strip("'&./-")
        if token:
            cleaned.append(token)
    return cleaned


def content_tokens(text: str) -> list[str]:
    """Tokens with retrieval signal: no stopwords, no single characters."""
    return [t for t in tokenize(text) if len(t) > 1 and t not in STOPWORDS]


def match_key(token: str) -> str:
    """Very light normalisation used only for term-coverage matching."""
    t = token.strip("'&./-")
    if len(t) > 4 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 4 and t.endswith("es") and not t.endswith("ses"):
        return t[:-2]
    if len(t) > 4 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def match_keys(tokens: list[str]) -> set[str]:
    return {match_key(t) for t in tokens if t}


def split_sentences(text: str) -> list[str]:
    parts = [p.strip(" \t-*#") for p in _SENTENCE_RE.split(text or "")]
    out: list[str] = []
    for part in parts:
        if len(part) < 15:
            continue
        out.append(re.sub(r"\s+", " ", part).strip())
    return out


def truncate(text: str, limit: int = 320) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0] + "…"


def token_count(text: str) -> int:
    return len(tokenize(text))
