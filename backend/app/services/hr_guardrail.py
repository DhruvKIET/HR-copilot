"""Deterministic HR-topic guardrail.

Runs before retrieval/web tools. Classifies the safe normalized request as
``hr``, ``non_hr``, ``greeting``, ``ambiguous`` or ``mixed``. Sensitive HR
topics remain ``hr`` so the existing escalation rules apply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .prompt_security import get_defense
from .query_understanding import (
    _detect_sensitive,
    _is_smalltalk,
    _normalize_slang,
    _strip_greeting,
)
from .text_utils import content_tokens, normalize_text

HR_PHRASES: tuple[str, ...] = (
    # leave / attendance
    "leave", "vacation", "pto", "paid time off", "holiday", "sick", "casual",
    "annual leave", "maternity", "paternity", "parental", "bereavement", "sabbatical",
    "absence", "attendance", "time off", "work from home", "remote work", "hybrid",
    # benefits / wellbeing
    "benefit", "benefits", "insurance", "health cover", "medical cover", "dental",
    "wellness", "gym", "provident fund", "gratuity", "pension", "espp", "stock option",
    "employee assistance", "eap",
    # payroll / compensation
    "payroll", "salary", "payslip", "pay slip", "deduction", "compensation", "bonus",
    "increment", "salary band", "tax",
    # onboarding / offboarding / recruitment
    "onboarding", "offboarding", "probation", "joining", "new joiner", "induction",
    "notice period", "confirmation", "recruitment", "hiring", "interview", "referral",
    "background check", "relocation", "resignation", "exit process",
    # performance / learning
    "performance", "appraisal", "rating", "promotion", "pip", "improvement plan",
    "training", "learning", "certification", "career development",
    # conduct / employee relations
    "conduct", "harassment", "discrimination", "ethics", "grievance", "retaliation",
    "employee relations", "workplace", "misconduct", "disciplinary",
    # expenses / travel
    "expense", "reimburse", "reimbursement", "travel policy", "per diem", "hotel",
    "meal", "cab", "mileage", "corporate card", "flight", "travel", "allowance",
    "business travel", "travel claim", "expense claim",
    # HR operations / policies
    "hr contact", "hr policy", "hr team", "handbook", "policy", "policies",
    "company procedure", "internal procedure", "code of conduct", "acceptable use",
    "it security", "password policy", "data protection", "vpn", "byod", "laptop",
    "employee handbook", "workplace policy", "manager", "manager's role",
)

NON_HR_PHRASES: tuple[str, ...] = (
    # general coding / homework
    "python", "javascript", "typescript", "java", "c++", "c#", "rust", "golang",
    "write code", "fix my code", "debug", "algorithm", "compile", "regex", "sql query",
    "react", "django", "node.js", "api endpoint", "leetcode", "homework", "assignment",
    "math problem", "equation", "integral", "derivative", "calculate",
    # trivia / entertainment
    "capital of", "weather", "temperature", "sports", "football", "cricket score",
    "movie", "film", "song", "lyrics", "recipe", "cook", "joke", "poem", "story",
    "game", "celebrity", "history of", "science", "space",
    # unrelated advice
    "investment", "stock tip", "crypto", "bitcoin", "trading", "personal finance",
    "medical advice", "diagnose", "symptom", "treatment", "personal legal advice",
    "relationship advice", "travel destination", "visa for tourism",
    # generic assistant asks
    "write an essay", "summarize this article", "translate this", "tell me a joke",
    "write a poem", "help me with my homework", "general knowledge",
)

_AMBIGUOUS_TOKENS = {
    "leave", "policy", "policies", "benefits", "benefit", "hr", "help", "question",
    "issue", "info", "information", "details", "explain", "please", "problem",
    "procedure", "process", "guide", "support", "need", "want", "know", "ask",
}

_GREETING_ONLY_RE = re.compile(
    r"^(?:hi+|hey+|hello+|hiya|howdy|yo+|greetings|namaste|good\s+(?:morning|afternoon|evening|day))(?:[\s,!.~-]+(?:there|all|everyone|folks|team))?[\s!.~-]*$",
    re.IGNORECASE,
)

_NON_HR_CLAUSE_SPLIT = re.compile(r"\b(?:and|also|plus|but|however)\b", re.IGNORECASE)


@dataclass
class HRTopicResult:
    classification: str  # hr | non_hr | greeting | ambiguous | mixed
    confidence: float
    reason: str
    category: str
    query_for_retrieval: str
    declined_note: str = ""
    greeting_prefix: bool = False

    @property
    def is_greeting(self) -> bool:
        return self.classification == "greeting"


def _count_hits(text: str, phrases: tuple[str, ...]) -> int:
    hits = 0
    for phrase in phrases:
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text):
            hits += 1
    return hits


def _first_hit(text: str, phrases: tuple[str, ...]) -> str | None:
    for phrase in phrases:
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text):
            return phrase
    return None


def _ambiguous(text: str, tokens: list[str]) -> bool:
    lowered = text.strip().lower()
    if not tokens:
        return True
    if len(tokens) == 1:
        return True
    if all(token in _AMBIGUOUS_TOKENS for token in tokens):
        return True
    if re.fullmatch(r"(?:what|which|tell me|explain)\s+(?:is|are)?\s*(?:the\s+)?(?:policy|policies|procedure|process)\??", lowered):
        return True
    if re.fullmatch(r"help(?:\s+me)?(?:\s+with)?(?:\s+my)?(?:\s+issue|\s+problem|\s+question)?", lowered):
        return True
    return False


def _hr_clause(text: str) -> str:
    parts = _NON_HR_CLAUSE_SPLIT.split(text)
    hr_parts = [part.strip() for part in parts if _count_hits(part, HR_PHRASES) > 0]
    if hr_parts:
        return " and ".join(hr_parts)
    return text


def classify_hr_topic(question: str) -> HRTopicResult:
    """Classify a request without calling any external provider.

    The function is total: any unexpected error falls back to a clarification
    request rather than crashing the agent or inventing policy.
    """
    try:
        normalized = _normalize_slang(normalize_text(question or "").lower()).strip()
        if not normalized:
            return HRTopicResult(
                "ambiguous", 0.9, "The message is empty.", "empty", question or "",
                "Please share the HR topic you need help with.",
            )

        # A greeting that contains a real HR question is processed as that question.
        greeting_prefix = False
        if _GREETING_ONLY_RE.fullmatch(normalized) or _is_smalltalk(normalized):
            stripped = _strip_greeting(normalized).strip()
            if not stripped or _GREETING_ONLY_RE.fullmatch(stripped) or _is_smalltalk(stripped):
                return HRTopicResult(
                    "greeting", 0.99, "Greeting or small talk only.", "greeting", normalized
                )
            greeting_prefix = True
            normalized = stripped

        sensitive = _detect_sensitive(normalized)
        if sensitive:
            return HRTopicResult(
                "hr",
                0.95,
                f"Sensitive employee-relations topic ({sensitive}); HR handling applies.",
                sensitive,
                normalized,
                greeting_prefix=greeting_prefix,
            )

        hr_hits = _count_hits(normalized, HR_PHRASES)
        non_hr_hits = _count_hits(normalized, NON_HR_PHRASES)
        tokens = [token for token in content_tokens(normalized) if token.strip()]

        # Explicit non-HR with no HR signal.
        if non_hr_hits and not hr_hits:
            phrase = _first_hit(normalized, NON_HR_PHRASES) or "unrelated topic"
            return HRTopicResult(
                "non_hr",
                0.9,
                f"Clearly unrelated to HR ({phrase}).",
                "unrelated",
                normalized,
                greeting_prefix=greeting_prefix,
            )

        # Mixed requests: keep the separable HR clause, decline the rest.
        if hr_hits and non_hr_hits:
            hr_part = _hr_clause(normalized)
            return HRTopicResult(
                "mixed",
                0.72,
                "The request mixes an HR question with unrelated content.",
                "mixed",
                hr_part,
                "I can only help with the HR-related part of that request.",
                greeting_prefix=greeting_prefix,
            )

        if hr_hits:
            if _ambiguous(normalized, tokens):
                return HRTopicResult(
                    "ambiguous",
                    0.75,
                    "An HR topic was mentioned but the request is underspecified.",
                    "hr",
                    normalized,
                    "Could you share the specific HR topic and what you need to know?",
                    greeting_prefix=greeting_prefix,
                )
            confidence = min(0.99, 0.62 + 0.08 * hr_hits)
            return HRTopicResult(
                "hr",
                confidence,
                f"Recognized HR domain ({_first_hit(normalized, HR_PHRASES) or 'employee policy'}).",
                "hr",
                normalized,
                greeting_prefix=greeting_prefix,
            )

        # No HR signal. Short/generic asks need clarification; clear unrelated
        # asks are refused. This avoids treating every short message as non-HR.
        if _ambiguous(normalized, tokens):
            return HRTopicResult(
                "ambiguous",
                0.7,
                "No specific HR topic was recognized.",
                "unknown",
                normalized,
                "Could you clarify whether this is about leave, benefits, payroll, onboarding, "
                "workplace conduct, expenses, or another company HR policy?",
                greeting_prefix=greeting_prefix,
            )

        return HRTopicResult(
            "non_hr",
            0.78,
            "No HR domain was recognized.",
            "unrelated",
            normalized,
            greeting_prefix=greeting_prefix,
        )
    except Exception:  # noqa: BLE001 - guardrail must never crash the agent
        defense = get_defense()
        safe = defense.screen_input(question or "")
        return HRTopicResult(
            "ambiguous",
            0.4,
            "The topic classifier could not evaluate this request safely.",
            "classifier_error",
            safe.safe_query if safe.blocked else (question or "")[:300],
            "Could you rephrase the HR question with a bit more detail?",
        )
