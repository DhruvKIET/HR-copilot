"""Transparent evidence-sufficiency scoring.

This is a heuristic, weighted checklist — **not** a calibrated probability.
Every component is exposed in the API response and the execution trace so a
reviewer can see exactly why an answer was or was not produced.

score = clamp(
    0.50 * coverage + 0.30 * confidence + 0.20 * authority
) * (0.60 + 0.40 * coverage)
  - contradiction_penalty

coverage     how much of the (IDF-weighted) question the evidence addresses
confidence   how concentrated and mutually consistent the evidence is
authority    regional applicability + policy freshness
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from ..models import User
from .hybrid_search import Evidence, RetrievalOutcome
from .query_understanding import QueryUnderstanding
from .text_utils import split_sentences

COUNT_HINTS = ("how many", "how much", "number of", "days", "limit", "amount", "entitlement")
_NUMBER_RE = re.compile(r"(?<![\d₹$])(\d{1,3})(?![\d.,%])")


@dataclass
class SufficiencyResult:
    score: float
    label: str
    coverage: float
    confidence: float
    authority: float
    contradiction_penalty: float
    explanation: str
    evidence_ids: list[str] = field(default_factory=list)
    missing_terms: list[str] = field(default_factory=list)
    contradiction: bool = False
    threshold: float = 0.40
    components: dict[str, float] = field(default_factory=dict)

    @property
    def below_threshold(self) -> bool:
        return self.score < self.threshold


def _label(score: float) -> str:
    if score >= 0.70:
        return "HIGH"
    if score >= 0.50:
        return "MEDIUM"
    return "LOW"


def _freshness(effective_date: str | None) -> float:
    if not effective_date:
        return 0.80
    try:
        effective = date.fromisoformat(effective_date)
    except ValueError:
        return 0.80
    months = max(0.0, (date.today() - effective).days / 30.44)
    if months <= 12:
        return 1.0
    if months <= 36:
        return 1.0 - 0.30 * (months - 12) / 24
    if months <= 60:
        return 0.70 - 0.20 * (months - 36) / 24
    return 0.50


def _authority(evidence: list[Evidence], user: User, policy_region: str | None = None) -> float:
    if not evidence:
        return 0.0
    region = policy_region or user.region
    weights = [0.5, 0.3, 0.2]
    total = 0.0
    weight_sum = 0.0
    for index, item in enumerate(evidence[:3]):
        weight = weights[index]
        regional = (
            1.0
            if user.role == "ceo" or item.region == region
            else 0.85  # global framework is a floor
        )
        score = regional * _freshness(item.effective_date)
        total += weight * score
        weight_sum += weight
    return total / weight_sum if weight_sum else 0.0


def _detect_contradiction(
    evidence: list[Evidence], query_weights: dict[str, float], query: QueryUnderstanding
) -> tuple[bool, str | None]:
    if not any(hint in query.normalized for hint in COUNT_HINTS):
        return False, None
    if not query_weights:
        return False, None

    # Anchor on the most distinctive question term, e.g. "casual" in
    # "how many casual leave days". Numbers found in sentences containing that
    # anchor are compared across documents of the same regional scope.
    anchor = max(query_weights, key=query_weights.get)
    anchor_re = re.compile(rf"\b{re.escape(anchor)}\w*\b", re.IGNORECASE)

    claims: dict[tuple[str, str], set[int]] = {}
    titles: dict[str, str] = {}
    for item in evidence[:8]:
        numbers: set[int] = set()
        for sentence in split_sentences(item.text):
            if not anchor_re.search(sentence):
                continue
            for match in _NUMBER_RE.findall(sentence):
                value = int(match)
                if 0 < value <= 60:  # plausible day/limit counts, ignores years and money
                    numbers.add(value)
        if numbers:
            key = (item.region, item.document_id)
            claims[key] = numbers
            titles[item.document_id] = item.title

    by_region: dict[str, list[tuple[str, set[int]]]] = {}
    for (region, document_id), numbers in claims.items():
        by_region.setdefault(region, []).append((document_id, numbers))

    for region, entries in by_region.items():
        if len(entries) < 2:
            continue
        union = set().union(*(numbers for _, numbers in entries))
        if len(union) > 1:
            names = ", ".join(titles[doc_id] for doc_id, _ in entries)
            return True, f"Conflicting {region} figures in: {names} (values {sorted(union)})."

    return False, None


def evaluate(
    retrieval: RetrievalOutcome,
    query: QueryUnderstanding,
    user: User,
    threshold: float,
) -> SufficiencyResult:
    evidence = retrieval.evidence
    if not evidence:
        return SufficiencyResult(
            score=0.0,
            label="LOW",
            coverage=0.0,
            confidence=0.0,
            authority=0.0,
            contradiction_penalty=0.0,
            explanation="No evidence was retrieved for this role and region.",
            evidence_ids=[],
            missing_terms=list(retrieval.term_weights.keys()),
            threshold=threshold,
            components={"coverage": 0.0, "confidence": 0.0, "authority": 0.0},
        )

    top3 = evidence[:3]
    term_weights = retrieval.term_weights
    union_keys = {
        key for item in top3 for key in _keys(item.text)
    }
    union_coverage = sum(w for key, w in term_weights.items() if key in union_keys)
    best_coverage = max(item.term_coverage for item in top3)
    coverage = 0.60 * union_coverage + 0.40 * best_coverage

    if best_coverage > 0:
        top5 = evidence[:5]
        key_counts: dict[str, int] = {}
        for item in top5:
            for key in _keys(item.text) & set(term_weights):
                key_counts[key] = key_counts.get(key, 0) + 1
        total_weight = sum(term_weights.values()) or 1.0
        agreement = sum(
            weight for key, weight in term_weights.items() if key_counts.get(key, 0) >= 2
        ) / total_weight
        confidence = 0.65 * best_coverage + 0.35 * agreement
    else:
        confidence = 0.0

    authority = _authority(evidence, user)

    contradiction, contradiction_note = _detect_contradiction(evidence, term_weights, query)
    penalty = 0.20 if contradiction else 0.0

    base = 0.50 * coverage + 0.30 * confidence + 0.20 * authority
    score = max(0.0, min(1.0, base * (0.60 + 0.40 * coverage) - penalty))

    covered = union_keys
    missing = [key for key in term_weights if key not in covered]

    explanation = (
        f"Coverage {coverage:.2f}, confidence {confidence:.2f}, authority {authority:.2f}"
        + (f", minus {penalty:.2f} for contradictory sources" if contradiction else "")
        + f" → {score:.2f} ({_label(score)}) using {len(evidence)} passage(s)."
    )
    if contradiction_note:
        explanation += " " + contradiction_note

    return SufficiencyResult(
        score=round(score, 4),
        label=_label(score),
        coverage=round(coverage, 4),
        confidence=round(confidence, 4),
        authority=round(authority, 4),
        contradiction_penalty=penalty,
        explanation=explanation,
        evidence_ids=[item.chunk_id for item in evidence],
        missing_terms=missing,
        contradiction=contradiction,
        threshold=threshold,
        components={
            "coverage": round(coverage, 4),
            "confidence": round(confidence, 4),
            "authority": round(authority, 4),
            "contradiction_penalty": penalty,
            "formula": "0.5*coverage + 0.3*confidence + 0.2*authority, scaled by (0.6+0.4*coverage)",
        },
    )


def _keys(text: str) -> set[str]:
    from .text_utils import match_keys, tokenize

    return match_keys(tokenize(text))
