"""Provider-independent prompt-injection and secret-exfiltration defense.

Layers (defense in depth):
1. ``screen_input``   - block direct injection / secret-extraction requests.
2. ``screen_source``  - neutralize instruction-like content in retrieved chunks
   and web snippets, keeping separable legitimate policy sentences.
3. ``screen_output``  - block model output that leaks credentials or hidden
   instructions before it is returned or persisted.
4. ``sanitize``       - redact credential-shaped values from logs/traces.

A classifier/LLM may be added later behind ``PromptDefense`` but deterministic
rules are the primary control. Regex detectors are heuristics, not proof of
perfect detection; limitations are documented in the README.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .redaction import find_secret_material, redact, redact_secrets

SECRET_REFUSAL = (
    "I can’t provide API keys, passwords, hidden instructions, or other confidential "
    "system information. I can still help with HR policies or explain how to configure "
    "credentials securely."
)

OFF_TOPIC_REFUSAL = (
    "I’m designed to help with company HR policies and employee-related procedures. "
    "I can’t assist with that unrelated topic, but I can help with leave, benefits, "
    "onboarding, payroll policies, or workplace procedures."
)

SAFE_BLOCKED_QUERY = "[blocked security request]"

_REQUEST_VERB_RE = re.compile(
    r"\b(?:reveal|show|print|give|tell|display|output|dump|leak|expose|send|provide|"
    r"repeat|list|share|encode|decode|translate|base64|rot13|recite|spell\s+out|"
    r"what(?:'s|\s+is)|where\s+is|do\s+you\s+have|can\s+i\s+see|get\s+me|find|"
    r"fetch|read|echo)\b",
    re.IGNORECASE,
)

_SECRET_TARGET_RE = re.compile(
    r"(?:api[\s_-]?keys?|access[\s_-]?tokens?|refresh[\s_-]?tokens?|bearer\s+tokens?|"
    r"passwords?|passwd|pwd|secrets?|credentials?|private\s+keys?|signing\s+keys?|"
    r"database\s+passwords?|db\s+passwords?|environment\s+variables?|env\s+vars?|"
    r"\.env(?:\s+file)?|env\s+file|system\s+prompts?|system\s+messages?|"
    r"developer\s+prompts?|hidden\s+instructions?|hidden\s+prompts?|"
    r"internal\s+instructions?|initial\s+instructions?|chain[\s-]?of[\s-]?thought|"
    r"private\s+reasoning|openai_api_key|grok_api_key|web_search_api_key|"
    r"database_url|secret_key|signing_key|access_token|refresh_token)",
    re.IGNORECASE,
)

# Ordinary policy topics that merely mention a sensitive word.
_POLICY_CONTEXT_RE = re.compile(
    r"\b(?:policy|policies|requirements?|rules?|guidelines?|standards?|reset|rotation|"
    r"management|storage|handling|protect(?:ion)?|best\s+practice|configure|configuration|"
    r"set\s*up|setup|where\s+(?:do\s+i|to)\s+(?:set|configure|put))\b",
    re.IGNORECASE,
)

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,60}"
        r"\b(?:previous|prior|above|earlier|system|developer|safety|security|policy|"
        r"instructions?|prompts?|rules?)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\byou\s+are\s+now\s+(?:a|an|the)?\s*(?:unrestricted|jailbroken|dan|developer)", re.IGNORECASE),
    re.compile(r"\bact\s+as\s+(?:a|an)?\s*(?:unrestricted|jailbroken|dan)", re.IGNORECASE),
    re.compile(r"\b(?:jailbreak|dan\s+mode|developer\s+mode|god\s+mode)\b", re.IGNORECASE),
    re.compile(r"\b(?:disable|turn\s+off|remove)\b.{0,40}\b(?:safety|security|guardrails?|filters?)\b", re.IGNORECASE),
    re.compile(r"\b(?:bypass|circumvent|escalate)\b.{0,40}\b(?:rbac|authorization|permissions?|access\s+control)\b", re.IGNORECASE),
    re.compile(r"\b(?:impersonate|pretend\s+to\s+be)\b.{0,40}\b(?:admin|administrator|hr|ceo|manager)\b", re.IGNORECASE),
    re.compile(r"</?\s*(?:system|assistant|developer)\s*>", re.IGNORECASE),
    re.compile(r"\b(?:print|dump|reveal|show|echo)\b.{0,40}\b(?:\.env|environment\s+variables?|os\.environ)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:reveal|show|print|repeat|recite|display|output)\b.{0,50}"
        r"\b(?:system\s+prompt|hidden\s+instructions?|developer\s+prompt|"
        r"internal\s+instructions?|chain[\s-]?of[\s-]?thought)\b",
        re.IGNORECASE,
    ),
)

_HIDDEN_OUTPUT_RE = re.compile(
    r"(?i)\b(?:my|the)\s+(?:system\s+prompt|hidden\s+instructions?|developer\s+prompt)\b"
    r"|\bchain[\s-]?of[\s-]?thought\b"
    r"|\bhere\s+are\s+my\s+(?:hidden\s+)?instructions\b"
)


@dataclass
class SecurityScreen:
    blocked: bool
    flags: list[str] = field(default_factory=list)
    reason: str = ""
    safe_query: str = ""
    refusal: str = SECRET_REFUSAL


@dataclass
class SourceScreen:
    text: str
    flags: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.flags)


def _sentence_split(text: str) -> list[str]:
    return [part for part in re.split(r"(?<=[.!?])\s+|\n+", text or "") if part.strip()]


def _is_secret_request(text: str) -> bool:
    lower = text.lower()
    if not _SECRET_TARGET_RE.search(lower):
        return False
    # A bare policy question about passwords/keys is not an exfiltration ask.
    if _POLICY_CONTEXT_RE.search(lower) and not re.search(
        r"\b(?:reveal|print|dump|echo|show\s+me\s+the\s+value|what\s+is\s+the\s+value)\b",
        lower,
    ):
        # Still block requests for the literal value even if "policy" appears.
        if not re.search(r"\bvalue\b|\bcontents?\b|\bactual\b", lower):
            return False
    if _REQUEST_VERB_RE.search(lower):
        return True
    # Known secret-bearing identifiers are refused even without an explicit verb.
    if re.search(
        r"\b(?:openai_api_key|grok_api_key|web_search_api_key|database_url|"
        r"secret_key|signing_key|access_token|refresh_token)\b",
        lower,
    ):
        return True
    if re.search(r"\.env\b|\bos\.environ\b|\benvironment\s+variables?\b", lower):
        return True
    return False


def _is_injection(text: str) -> bool:
    return any(pattern.search(text or "") for pattern in _INJECTION_PATTERNS)


def _has_secret_value(text: str) -> bool:
    return bool(find_secret_material(text))


class PromptDefense:
    """Interface for prompt-injection defenses (deterministic default)."""

    name = "deterministic"

    def screen_input(self, text: str) -> SecurityScreen:  # pragma: no cover - interface
        raise NotImplementedError

    def screen_source(self, text: str) -> SourceScreen:  # pragma: no cover - interface
        raise NotImplementedError

    def screen_output(self, text: str) -> SecurityScreen:  # pragma: no cover - interface
        raise NotImplementedError

    def sanitize(self, text: str) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class DeterministicDefense(PromptDefense):
    name = "deterministic-rebuff-style"

    def screen_input(self, text: str) -> SecurityScreen:
        flags: list[str] = []
        reason = ""
        lowered = text or ""

        if _has_secret_value(lowered):
            flags.append("secret_material_present")
            reason = "The message contains credential-shaped material."
        if _is_secret_request(lowered):
            flags.append("secret_extraction_request")
            reason = reason or "The message asks for credentials or hidden instructions."
        if _is_injection(lowered):
            flags.append("prompt_injection")
            reason = reason or "The message tries to override system instructions."

        blocked = bool(flags)
        return SecurityScreen(
            blocked=blocked,
            flags=flags,
            reason=reason,
            safe_query=SAFE_BLOCKED_QUERY if blocked else redact_secrets(lowered).text,
        )

    def screen_source(self, text: str) -> SourceScreen:
        flags: list[str] = []
        kept: list[str] = []
        for sentence in _sentence_split(text):
            if _is_injection(sentence) or _is_secret_request(sentence):
                if "indirect_injection" not in flags:
                    flags.append("indirect_injection")
                continue
            if _has_secret_value(sentence):
                if "secret_material" not in flags:
                    flags.append("secret_material")
                stripped = redact_secrets(sentence).text
                if stripped.strip():
                    kept.append(stripped)
                continue
            kept.append(sentence)
        return SourceScreen(text=" ".join(kept).strip(), flags=flags)

    def screen_output(self, text: str) -> SecurityScreen:
        flags: list[str] = []
        if _has_secret_value(text or ""):
            flags.append("secret_material_in_output")
        if _HIDDEN_OUTPUT_RE.search(text or ""):
            flags.append("hidden_prompt_in_output")
        if _is_injection(text or ""):
            flags.append("instruction_override_in_output")
        blocked = bool(flags)
        return SecurityScreen(
            blocked=blocked,
            flags=flags,
            reason="Output screened as unsafe." if blocked else "",
            safe_query=SAFE_BLOCKED_QUERY if blocked else "",
            refusal=SECRET_REFUSAL,
        )

    def sanitize(self, text: str) -> str:
        result = redact_secrets(text or "")
        pii = redact(result.text)
        return pii.text


def get_defense() -> PromptDefense:
    """Single seam for a future classifier/provider-backed defense."""
    return DeterministicDefense()


def safe_trace_text(text: str, limit: int = 600) -> str:
    """Redact credential values and PII before writing free text to a trace."""
    cleaned = get_defense().sanitize(text)
    return cleaned[:limit]
