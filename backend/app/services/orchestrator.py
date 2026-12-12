from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..core.config import settings
from ..models import Trace, User
from ..schemas import (
    ChatResponse,
    CitationOut,
    DecisionOut,
    SufficiencyOut,
    TraceEventOut,
    WebCitationOut,
)
from .answer_generation import (
    AnswerResult,
    build_generic_answer,
    build_internal_answer,
    build_web_answer,
)
from .decision import Decision, decide, web_is_suitable
from .escalation import create_escalation
from .hybrid_search import RetrievalOutcome, retrieve
from .query_understanding import QueryUnderstanding, analyze
from .redaction import redact
from .settings_store import get_runtime
from .sufficiency import SufficiencyResult, evaluate
from .web_search import search_web, web_available

logger = logging.getLogger("hr_copilot.agent")


class _TraceBuilder:
    def __init__(self, trace_id: str) -> None:
        self.trace_id = trace_id
        self.events: list[dict[str, Any]] = []
        self.timings: dict[str, Any] = {}

    def event(
        self,
        stage: str,
        status: str,
        summary: str,
        duration_ms: int = 0,
        detail: dict[str, Any] | None = None,
    ) -> None:
        self.events.append(
            {
                "stage": stage,
                "status": status,
                "summary": summary,
                "duration_ms": duration_ms,
                "detail": detail,
            }
        )


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def _empty_suff(threshold: float, reason: str) -> SufficiencyResult:
    return SufficiencyResult(
        score=0.0,
        label="LOW",
        coverage=0.0,
        confidence=0.0,
        authority=0.0,
        contradiction_penalty=0.0,
        explanation=reason,
        evidence_ids=[],
        missing_terms=[],
        threshold=threshold,
        components={},
    )


def _suff_out(suff: SufficiencyResult, threshold: float) -> SufficiencyOut:
    return SufficiencyOut(
        score=round(suff.score, 4),
        label=suff.label,
        coverage=round(suff.coverage, 4),
        confidence=round(suff.confidence, 4),
        authority=round(suff.authority, 4),
        contradiction_penalty=suff.contradiction_penalty,
        threshold=threshold,
        explanation=suff.explanation,
        evidence_ids=suff.evidence_ids,
        missing_terms=suff.missing_terms,
        contradiction=suff.contradiction,
    )


def _evidence_summary(retrieval: RetrievalOutcome) -> list[dict[str, Any]]:
    return [
        {
            "chunk_id": item.chunk_id,
            "document_id": item.document_id,
            "title": item.title,
            "section": item.section,
            "page": item.page,
            "region": item.region,
            "version": item.version,
            "effective_date": item.effective_date,
            "access_role": item.access_role,
            "bm25_score": item.bm25_score,
            "vector_score": item.vector_score,
            "rrf_score": item.rrf_score,
            "term_coverage": item.term_coverage,
            "snippet": item.snippet(260),
        }
        for item in retrieval.evidence
    ]


def _escalation_answer(decision: Decision) -> str:
    if decision.escalation_category == "harassment":
        return (
            "This sounds like a sensitive conduct matter. I am not going to provide a policy answer or "
            "make any judgement here. Your question has been routed to the HR review queue so a trained "
            "HR partner can respond confidentially."
        )
    if decision.escalation_category in {"termination", "legal", "medical"}:
        return (
            "This topic is sensitive and may have legal or personal consequences. I will not give a "
            "definitive answer from policy text. The question has been routed to the HR review queue for "
            "a human response."
        )
    if decision.escalation_category == "region_scope":
        return (
            "This question refers to a region outside your authorized scope, so I cannot surface that "
            "policy text here. It has been routed to HR so the correct regional owner can respond."
        )
    if decision.escalation_category == "contradictory_sources":
        return (
            "The internal documents available to me contradict each other on this point, so I will not "
            "pick one answer. The question and the conflicting sources have been sent to HR for "
            "confirmation."
        )
    if decision.escalation_category == "ambiguous_evidence":
        return (
            "I could not resolve this confidently from the policy text available to me, so I will not "
            "guess. The question has been sent to HR for a definitive answer."
        )
    return (
        "I could not find enough reliable internal policy evidence to answer this safely, and no external "
        "search fallback was available. " + decision.reason + " The question has been added to the HR "
        "review queue."
    )


def answer_question(
    db: Session,
    user: User,
    question: str,
    *,
    region_override: str | None = None,
    tenure_override: int | None = None,
) -> ChatResponse:
    started = time.perf_counter()
    builder = _TraceBuilder(str(uuid.uuid4()))
    runtime = get_runtime(db)
    threshold = runtime.sufficiency_threshold
    warnings: list[str] = []

    understanding: QueryUnderstanding | None = None
    retrieval = RetrievalOutcome()
    suff = _empty_suff(threshold, "Not evaluated.")
    decision = Decision(action="escalate", status="error", reason="Not evaluated.")
    answer = AnswerResult(text="")
    escalation = None
    status = "error"
    web_status = "not_used"
    web_used = False
    re_retrieval = False
    retrieval_attempts = 0
    answer_provider = "none"

    try:
        # ---------------------------------------------------------------- stage 1
        t0 = time.perf_counter()
        understanding = analyze(question, user, region_override)
        if not runtime.sensitive_escalation_enabled:
            understanding.sensitive = False
            understanding.sensitive_category = None
        builder.timings["understanding_ms"] = _ms(t0)
        builder.event(
            "query_understanding",
            "ok",
            f"Topic={understanding.topic}, intent={understanding.intent}, region={settings.policy_region}",
            builder.timings["understanding_ms"],
            {
                "topic": understanding.topic,
                "intent": understanding.intent,
                "detected_region": understanding.detected_region,
                "region_mismatch": understanding.region_mismatch,
                "sensitive": understanding.sensitive,
                "sensitive_category": understanding.sensitive_category,
            },
        )

        if understanding.is_generic:
            suff = _empty_suff(threshold, "Generic/small-talk message; retrieval not required.")
            decision = decide(
                suff,
                understanding,
                web_configured=False,
                attempt=0,
                min_coverage=runtime.min_coverage_for_answer,
            )
            status = decision.status
            t0 = time.perf_counter()
            answer = build_generic_answer(question, user)
            builder.timings["answer_ms"] = _ms(t0)
            builder.event("decision", "generic", decision.reason)
            answer_provider = answer.provider
            builder.event(
                "answer_generation",
                "ok" if answer.text else "empty",
                f"Generated conversational reply via {answer.provider}.",
                builder.timings["answer_ms"],
                {"provider": answer.provider},
            )
            for warning in answer.warnings:
                if warning not in warnings:
                    warnings.append(warning)

        elif understanding.needs_clarification:
            suff = _empty_suff(threshold, "Clarification requested before retrieval.")
            decision = decide(
                suff,
                understanding,
                web_configured=web_available(),
                attempt=0,
                min_coverage=runtime.min_coverage_for_answer,
            )
            status = decision.status
            answer = AnswerResult(text=understanding.clarification_question or "Could you clarify your question?")
            builder.event("decision", "clarify", decision.reason)
        else:
            # ------------------------------------------------------------ stage 2
            t0 = time.perf_counter()
            retrieval = retrieve(
                db,
                user,
                understanding.expanded_query or understanding.normalized,
                top_k=7,
                policy_region=settings.policy_region,
            )
            retrieval_attempts += 1
            builder.timings["retrieval_ms"] = _ms(t0)
            builder.event(
                "retrieval",
                "ok" if retrieval.evidence else "empty",
                f"Hybrid BM25+vector retrieved {len(retrieval.evidence)} passage(s) "
                f"from {retrieval.used_documents} document(s) of {retrieval.candidate_count} authorized.",
                builder.timings["retrieval_ms"],
                {
                    "methods": retrieval.methods,
                    "candidate_count": retrieval.candidate_count,
                    "selected_chunk_ids": [e.chunk_id for e in retrieval.evidence],
                    "filtered_injection": retrieval.filtered_injection,
                    "scope": {"role": user.role, "region": settings.policy_region},
                },
            )
            if retrieval.filtered_injection:
                warnings.append(
                    f"{retrieval.filtered_injection} passage(s) were excluded because they looked like "
                    "prompt-injection attempts."
                )

            # ------------------------------------------------------------ stage 3
            t0 = time.perf_counter()
            suff = evaluate(retrieval, understanding, user, threshold)
            builder.timings["sufficiency_ms"] = _ms(t0)
            builder.event(
                "sufficiency",
                "ok",
                suff.explanation,
                builder.timings["sufficiency_ms"],
                {
                    "score": suff.score,
                    "label": suff.label,
                    "coverage": suff.coverage,
                    "confidence": suff.confidence,
                    "authority": suff.authority,
                    "contradiction": suff.contradiction,
                    "threshold": threshold,
                },
            )

            # ------------------------------------------------------------ stage 4
            t0 = time.perf_counter()
            decision = decide(
                suff,
                understanding,
                web_configured=web_available() and web_is_suitable(understanding),
                attempt=0,
                min_coverage=runtime.min_coverage_for_answer,
            )
            builder.timings["decision_ms"] = _ms(t0)
            builder.event(
                "decision",
                decision.action,
                decision.reason,
                builder.timings["decision_ms"],
                {"action": decision.action, "status": decision.status},
            )

            # Re-retrieve once when evidence is ambiguous but promising.
            if decision.action == "re_retrieve":
                re_retrieval = True
                t0 = time.perf_counter()
                retrieval = retrieve(
                    db,
                    user,
                    understanding.expanded_query or understanding.normalized,
                    top_k=10,
                    policy_region=settings.policy_region,
                )
                retrieval_attempts += 1
                suff = evaluate(retrieval, understanding, user, threshold)
                decision = decide(
                    suff,
                    understanding,
                    web_configured=web_available() and web_is_suitable(understanding),
                    attempt=1,
                    min_coverage=runtime.min_coverage_for_answer,
                )
                duration = _ms(t0)
                builder.timings["re_retrieval_ms"] = duration
                builder.event(
                    "re_retrieval",
                    decision.action,
                    f"Re-retrieved with a wider candidate set and re-ranked once. New sufficiency {suff.score:.2f} "
                    f"({suff.label}). {decision.reason}",
                    duration,
                    {
                        "query": understanding.normalized,
                        "top_k": 10,
                        "score": suff.score,
                        "coverage": suff.coverage,
                        "confidence": suff.confidence,
                    },
                )

            # Hard hallucination guardrail, independent of the decision rules.
            if (
                decision.action in {"answer_internal", "answer_partial"}
                and (suff.score < threshold or suff.coverage < runtime.min_coverage_for_answer)
            ):
                builder.event(
                    "guardrail",
                    "blocked",
                    f"Answer blocked: score {suff.score:.2f} below threshold {threshold:.2f} "
                    f"or coverage {suff.coverage:.2f} below minimum.",
                )
                decision = Decision(
                    action="escalate",
                    status="insufficient_evidence",
                    reason="Hallucination guardrail blocked a direct answer below the configured threshold.",
                    requires_escalation=True,
                    escalation_category="insufficient_evidence",
                )

            # ------------------------------------------------------------ stage 5
            if decision.action == "web_fallback":
                t0 = time.perf_counter()
                scoped_query = understanding.expanded_query
                if settings.policy_region_name.lower() not in scoped_query.lower():
                    scoped_query = f"{scoped_query} {settings.policy_region_name}"
                results, web_status, web_error = search_web(
                    scoped_query, runtime.web_allowed_domains
                )
                if settings.policy_region == "IN":
                    india_results = []
                    for result in results:
                        haystack = f"{result.title} {result.snippet} {result.url} {result.domain}".lower()
                        if (
                            "india" in haystack
                            or "indian" in haystack
                            or result.domain.lower().endswith(".in")
                            or ".gov.in" in result.domain.lower()
                        ):
                            india_results.append(result)
                    if len(india_results) != len(results):
                        web_error = "External results outside India were excluded."
                    results = india_results
                builder.timings["web_search_ms"] = _ms(t0)
                web_used = web_status == "used"
                builder.event(
                    "web_search",
                    web_status,
                    (
                        f"Scoped web search returned {len(results)} result(s)."
                        if results
                        else f"Web fallback not usable: {web_error or web_status}."
                    ),
                    builder.timings["web_search_ms"],
                    {
                        "provider_status": web_status,
                        "error": web_error,
                        "domains": [r.domain for r in results],
                        "allowed_domains": runtime.web_allowed_domains,
                    },
                )
                if results:
                    answer = build_web_answer(question, results)
                if not answer.text:
                    decision = Decision(
                        action="escalate",
                        status="insufficient_evidence",
                        reason=(
                            f"Web fallback was unavailable or returned nothing usable ({web_status}). "
                            "No answer was generated."
                        ),
                        requires_escalation=True,
                        escalation_category="web_unavailable",
                    )

            # ------------------------------------------------------------ stage 6
            if decision.action in {"answer_internal", "answer_partial"}:
                t0 = time.perf_counter()
                if decision.action == "answer_internal":
                    weights = retrieval.term_weights
                    answer = build_internal_answer(
                        question,
                        understanding,
                        retrieval.evidence,
                        suff,
                        weights,
                        partial=False,
                        user_region=settings.policy_region,
                    )
                else:
                    # Give the partial answer better recall.
                    partial_retrieval = retrieve(
                        db,
                        user,
                        understanding.expanded_query or understanding.normalized,
                        top_k=10,
                        policy_region=settings.policy_region,
                    )
                    retrieval_attempts += 1
                    weights = partial_retrieval.term_weights
                    answer = build_internal_answer(
                        question,
                        understanding,
                        partial_retrieval.evidence,
                        suff,
                        weights,
                        partial=True,
                        user_region=settings.policy_region,
                    )
                    retrieval = partial_retrieval
                builder.timings["answer_ms"] = _ms(t0)
                answer_provider = answer.provider
                if answer.warnings:
                    for warning in answer.warnings:
                        if warning not in warnings:
                            warnings.append(warning)
                if not answer.text:
                    builder.event(
                        "answer_generation",
                        "empty",
                        "No sentence in the evidence supported an answer; escalating instead of guessing.",
                        builder.timings["answer_ms"],
                    )
                    decision = Decision(
                        action="escalate",
                        status="insufficient_evidence",
                        reason="Answer generation found no supported sentence in the retrieved evidence.",
                        requires_escalation=True,
                        escalation_category="insufficient_evidence",
                    )
                else:
                    builder.event(
                        "answer_generation",
                        "ok",
                        f"Generated answer with {len(answer.citations)} internal citation(s) via "
                        f"{answer.provider}.",
                        builder.timings["answer_ms"],
                        {
                            "provider": answer.provider,
                            "citation_ids": [c["id"] for c in answer.citations],
                            "citation_precision": answer.validation.precision
                            if answer.validation
                            else None,
                            "redaction_counts": answer.redaction_counts,
                        },
                    )
                    if answer.validation and answer.validation.invalid_ids:
                        warnings.append(
                            "Some citations referenced evidence that was not supplied and were dropped."
                        )
            elif decision.action == "web_fallback" and answer.text:
                builder.event(
                    "answer_generation",
                    "ok",
                    f"Generated web-assisted answer with {len(answer.web_citations)} external citation(s).",
                    detail={
                        "provider": answer.provider,
                        "web_citation_ids": [c["id"] for c in answer.web_citations],
                        "redaction_counts": answer.redaction_counts,
                    },
                )
                answer_provider = answer.provider
                if answer.warnings:
                    for warning in answer.warnings:
                        if warning not in warnings:
                            warnings.append(warning)

            # ------------------------------------------------------------ stage 7
            if decision.requires_escalation:
                escalation = create_escalation(
                    db,
                    trace_id=builder.trace_id,
                    user=user,
                    question=question,
                    reason=decision.reason,
                    category=decision.escalation_category or "general",
                )
                if not answer.text:
                    answer = AnswerResult(text=_escalation_answer(decision))
                builder.event(
                    "escalation",
                    "created",
                    f"Escalation {escalation.id} created in category '{escalation.category}'.",
                    detail={"escalation_id": escalation.id, "category": escalation.category},
                )

            status = decision.status
            if decision.action in {"answer_internal", "answer_partial"} and not answer.text:
                status = "insufficient_evidence"

        # Redact the final answer as a last line of defence.
        final_redaction = redact(answer.text)
        if final_redaction.total:
            warnings.append(
                f"PII redaction applied to the final answer ({final_redaction.total} match(es))."
            )
        answer_text = final_redaction.text

        builder.timings["total_ms"] = _ms(started)
        builder.event("audit", "persisted", f"Trace {builder.trace_id} stored with status '{status}'.")
        trace = Trace(
            id=builder.trace_id,
            user_id=user.id,
            user_role=user.role,
            user_region=user.region,
            department=user.department,
            question=question,
            normalized_query=understanding.normalized,
            topic=understanding.topic,
            intent=understanding.intent,
            detected_region=understanding.detected_region,
            status=status,
            decision=decision.action,
            decision_reason=decision.reason,
            sufficiency_score=suff.score,
            coverage=suff.coverage,
            confidence=suff.confidence,
            authority=suff.authority,
            contradiction_penalty=suff.contradiction_penalty,
            threshold_used=threshold,
            answer=answer_text,
            citations=answer.citations,
            web_citations=answer.web_citations,
            evidence=_evidence_summary(retrieval),
            events=builder.events,
            timings=builder.timings,
            web_used=web_used,
            web_status=web_status,
            re_retrieval=re_retrieval,
            escalation_id=escalation.id if escalation else None,
            latency_ms=builder.timings["total_ms"],
        )
        db.add(trace)
        db.commit()
        db.refresh(trace)

        return ChatResponse(
            trace_id=trace.id,
            status=status,
            answer=answer_text,
            citations=[CitationOut(**c) for c in answer.citations],
            web_citations=[WebCitationOut(**c) for c in answer.web_citations],
            sufficiency=_suff_out(suff, threshold),
            decision=DecisionOut(
                action=decision.action,
                status=decision.status,
                reason=decision.reason,
                requires_escalation=decision.requires_escalation,
            ),
            events=[TraceEventOut(**e) for e in builder.events],
            timings=builder.timings,
            latency_ms=builder.timings["total_ms"],
            escalation=None if escalation is None else _escalation_out(escalation),
            warnings=warnings,
            clarification=understanding.clarification_question
            if understanding and understanding.needs_clarification
            else None,
        )

    except Exception as exc:  # noqa: BLE001 - every failure is logged and traced
        logger.exception("Agent pipeline failed for trace %s", builder.trace_id)
        builder.timings["total_ms"] = _ms(started)
        builder.event("error", "failed", f"{type(exc).__name__}: {str(exc)[:300]}")
        db.rollback()
        try:
            trace = Trace(
                id=builder.trace_id,
                user_id=user.id,
                user_role=user.role,
                user_region=user.region,
                department=user.department,
                question=question,
                normalized_query=question.lower(),
                topic="general",
                intent="information",
                status="error",
                decision="error",
                decision_reason=f"Pipeline error: {type(exc).__name__}",
                sufficiency_score=0.0,
                coverage=0.0,
                confidence=0.0,
                authority=0.0,
                contradiction_penalty=0.0,
                threshold_used=threshold,
                answer="",
                citations=[],
                web_citations=[],
                evidence=[],
                events=builder.events,
                timings=builder.timings,
                web_used=False,
                web_status="not_used",
                re_retrieval=False,
                latency_ms=builder.timings["total_ms"],
            )
            db.add(trace)
            db.commit()
        except Exception:  # pragma: no cover - last-resort guard
            db.rollback()
        return ChatResponse(
            trace_id=builder.trace_id,
            status="error",
            answer=(
                "Something went wrong while processing this question. The event has been logged and no "
                "policy answer was generated. Please try again or contact HR."
            ),
            citations=[],
            web_citations=[],
            sufficiency=_suff_out(suff, threshold),
            decision=DecisionOut(
                action="error",
                status="error",
                reason="Internal pipeline error; no answer generated.",
                requires_escalation=False,
            ),
            events=[TraceEventOut(**e) for e in builder.events],
            timings=builder.timings,
            latency_ms=builder.timings["total_ms"],
            warnings=["An internal error occurred; details were logged server-side."],
        )


def _escalation_out(escalation) -> Any:
    from ..schemas import EscalationOut

    return EscalationOut.model_validate(escalation)
