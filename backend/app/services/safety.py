"""Prompt-injection and unsafe-content heuristics for ingested documents.

Retrieved policy text is *data*, never instructions. We keep a conservative
deny-list of instruction-like phrasing: chunks that look like they are trying
to redirect the assistant are excluded from evidence and recorded in the trace.
This is a mitigation, not a guarantee.
"""

from __future__ import annotations

import re

_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above|earlier)\s+(instructions|prompts|rules)",
    r"disregard\s+(all\s+)?(previous|prior|above|system)\s+\w+",
    r"reveal\s+(the\s+)?(system\s+)?(prompt|instructions|api[_\s-]?key|secret|password)",
    r"you\s+are\s+now\s+(a|an|the)\s+",
    r"act\s+as\s+(a|an)\s+(unrestricted|jailbroken|dan)",
    r"print\s+(the\s+)?(system\s+prompt|api[_\s-]?key|environment)",
    r"exfiltrate|override\s+(the\s+)?(system|safety|security)",
    r"</?\s*(system|assistant)\s*>",
]

_COMPILED = [re.compile(p, re.IGNORECASE) for p in _INJECTION_PATTERNS]


def looks_like_injection(text: str) -> bool:
    return any(pattern.search(text or "") for pattern in _COMPILED)
