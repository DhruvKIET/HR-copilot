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


# ---------------------------------------------------------------- secret values
# These patterns deliberately target credential *values*, not ordinary policy
# phrases such as "password policy" or "API key rotation".
_SECRET_VALUE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("API_KEY", re.compile(r"\bsk-(?:or-)?[A-Za-z0-9_-]{16,}\b")),
    ("API_KEY", re.compile(r"\bxai-[A-Za-z0-9_-]{16,}\b")),
    ("API_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("API_KEY", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("API_KEY", re.compile(r"\btvly-[A-Za-z0-9_-]{16,}\b")),
    ("BEARER_TOKEN", re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}\b")),
    (
        "ENV_SECRET",
        re.compile(
            r"(?im)^\s*(?:OPENAI_API_KEY|GROK_API_KEY|WEB_SEARCH_API_KEY|"
            r"DATABASE_URL|SECRET_KEY|SIGNING_KEY|ACCESS_TOKEN|REFRESH_TOKEN)"
            r"\s*=\s*\S+"
        ),
    ),
    (
        "PASSWORD_VALUE",
        re.compile(
            r"(?i)\b(?:password|passwd|pwd|db_password|database_password)"
            r"\s*[:=]\s*[^\s,;]{4,}"
        ),
    ),
    (
        "PRIVATE_KEY",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
    ),
]

_COMPILED_SECRETS = _SECRET_VALUE_PATTERNS


def find_secret_material(text: str) -> list[str]:
    """Return labels for credential-like values found in untrusted text."""
    labels: list[str] = []
    for label, pattern in _COMPILED_SECRETS:
        if pattern.search(text or ""):
            if label not in labels:
                labels.append(label)
    return labels


def redact_secrets(text: str) -> RedactionResult:
    """Mask credential-shaped values so they never reach logs or API payloads."""
    counts: dict[str, int] = {}
    output = text or ""
    for label, pattern in _COMPILED_SECRETS:
        output, replaced = pattern.subn(f"[REDACTED_{label}]", output)
        if replaced:
            counts[label] = counts.get(label, 0) + replaced
    return RedactionResult(text=output, counts=counts)
