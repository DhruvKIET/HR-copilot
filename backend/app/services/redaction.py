"""Regex-based PII redaction.

Applied at ingestion and again immediately before evidence is assembled into
LLM context. Regex redaction is *not* perfect — it will miss unusual formats
and can over-redact. That limitation is surfaced in the UI and docs rather
than claiming complete PII detection.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("AADHAAR", re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    (
        # Requires separators (space, dash, dot, parentheses) so that ordinary
        # policy figures such as "24 working days" are never redacted.
        "PHONE",
        re.compile(
            r"(?<![\d+])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,5}\)|\d{2,5})[\s.-]\d{3,5}"
            r"(?:[\s.-]\d{3,5})?(?!\d)"
        ),
    ),
]


@dataclass
class RedactionResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def redact(text: str) -> RedactionResult:
    counts: dict[str, int] = {}
    output = text or ""
    for label, pattern in _PATTERNS:
        output, replaced = pattern.subn(f"[REDACTED_{label}]", output)
        if replaced:
            counts[label] = replaced
    return RedactionResult(text=output, counts=counts)


def redaction_summary(counts: dict[str, int]) -> str:
    if not counts:
        return "no PII patterns matched"
    parts = [f"{label}×{count}" for label, count in sorted(counts.items())]
    return "redacted " + ", ".join(parts) + " (regex heuristic)"
