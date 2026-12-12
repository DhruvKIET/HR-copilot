from __future__ import annotations

from dataclasses import dataclass

from .query_understanding import QueryUnderstanding
from .sufficiency import SufficiencyResult

INTERNAL_ONLY_HINTS = (
    "my balance",
    "my leave balance",
    "our policy",
    "company policy",
    "internal policy",
    "my entitlement",
    "our handbook",
    "my manager",
)


@dataclass
class Decision:
    action: str  # answer_internal | answer_partial | web_fallback | re_retrieve | escalate | clarify
    status: str
    reason: str
    requires_escalation: bool = False
    escalation_category: str | None = None


def web_is_suitable(understanding: QueryUnderstanding) -> bool:
    """Web search supplements; it cannot know internal company policy."""
    text = understanding.normalized
    if any(hint in text for hint in INTERNAL_ONLY_HINTS):
        return False
    return understanding.topic in {"leave", "benefits", "general", "onboarding", "expenses"}


def decide(
    sufficiency: SufficiencyResult,
    understanding: QueryUnderstanding,
    *,
    web_configured: bool,
    attempt: int,
    min_coverage: float,
) -> Decision:
    suitable = web_is_suitable(understanding)

    if understanding.is_generic:
        return Decision(
            action="answer_generic",
            status="answered_generic",
            reason="Generic or conversational message handled by the assistant without retrieval.",
        )

    if understanding.needs_clarification:
        return Decision(
            action="clarify",
            status="clarification_needed",
            reason="The question is too underspecified to retrieve reliable evidence.",
        )

    if understanding.sensitive:
        return Decision(
            action="escalate",
            status="needs_hr_review",
            reason=(
                f"Sensitive topic detected ({understanding.sensitive_category}); routed to HR review "
                "instead of giving a consequential answer."
            ),
            requires_escalation=True,
            escalation_category=understanding.sensitive_category or "sensitive",
        )

    if understanding.region_mismatch:
        return Decision(
            action="escalate",
            status="needs_hr_review",
            reason=(
                "The question references a region outside this employee's authorized scope; "
                "cross-region policy text is not surfaced."
            ),
            requires_escalation=True,
            escalation_category="region_scope",
        )

    if sufficiency.contradiction:
        return Decision(
            action="escalate",
            status="needs_hr_review",
            reason=(
                "Retrieved sources contradict each other on the key figure; escalating rather than "
                "choosing one at random."
            ),
            requires_escalation=True,
            escalation_category="contradictory_sources",
        )

    below_guardrail = (
        sufficiency.score < sufficiency.threshold or sufficiency.coverage < min_coverage
    )
    if below_guardrail:
        if attempt == 0 and web_configured and suitable:
            return Decision(
                action="web_fallback",
                status="answered_web",
                reason=(
                    f"Internal evidence is below the {sufficiency.threshold:.2f} guardrail "
                    f"(score {sufficiency.score:.2f}, coverage {sufficiency.coverage:.2f}); "
                    "trying scoped web search."
                ),
            )
        return Decision(
            action="escalate",
            status="insufficient_evidence",
            reason=(
                f"Internal evidence is below the {sufficiency.threshold:.2f} guardrail "
                f"(score {sufficiency.score:.2f}, coverage {sufficiency.coverage:.2f}) and no usable "
                "external search fallback is available. No answer was generated."
            ),
            requires_escalation=True,
            escalation_category="insufficient_evidence",
        )

    high_coverage = sufficiency.coverage >= 0.60
    high_confidence = sufficiency.confidence >= 0.40

    if high_coverage and high_confidence:
        return Decision(
            action="answer_internal",
            status="answered_internal",
            reason="High coverage and high confidence: answer fully grounded in internal policy.",
        )

    if not high_coverage and high_confidence:
        return Decision(
            action="answer_partial",
            status="answered_partial",
            reason=(
                "Confidence is high but coverage is partial: answer only the supported part and flag "
                "the policy gap to HR."
            ),
            requires_escalation=True,
            escalation_category="policy_gap",
        )

    if high_coverage and not high_confidence:
        if attempt == 0:
            return Decision(
                action="re_retrieve",
                status="re_retrieval",
                reason="Coverage is high but confidence is low: expanding the query and re-ranking once.",
            )
        return Decision(
            action="escalate",
            status="needs_hr_review",
            reason="Evidence stayed ambiguous after a re-retrieval pass; escalating to HR.",
            requires_escalation=True,
            escalation_category="ambiguous_evidence",
        )

    if attempt == 0 and web_configured and suitable:
        return Decision(
            action="web_fallback",
            status="answered_web",
            reason="Internal coverage and confidence are both low; trying scoped web search.",
        )

    return Decision(
        action="escalate",
        status="insufficient_evidence",
        reason="Internal evidence is too weak to answer and no external fallback could be used.",
        requires_escalation=True,
        escalation_category="insufficient_evidence",
    )
