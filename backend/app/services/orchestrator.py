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
from .audit import record_event
from .decision import Decision, decide, web_is_suitable
from .escalation import create_escalation
from .hr_guardrail import HRTopicResult, classify_hr_topic
from .hybrid_search import RetrievalOutcome, retrieve
from .prompt_security import (
    OFF_TOPIC_REFUSAL,
    SECRET_REFUSAL,
    SecurityScreen,
    get_defense,
)
from .query_understanding import QueryUnderstanding, analyze
from .redaction import redact
from .settings_store import get_runtime
from .sufficiency import SufficiencyResult, evaluate
from .web_search import search_web, web_available

logger = logging.getLogger("hr_copilot.agent")

GREETING_ANSWER = (
    "Hello! I’m your HR Copilot. Ask me about company HR policies or procedures — "
    "for example leave, benefits, payroll, onboarding, expenses, or workplace conduct."
)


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


def _placeholders(threshold: float, question: str) -> tuple[QueryUnderstanding, SufficiencyResult, Decision, AnswerResult]:
    understanding = QueryUnderstanding(original=question, normalized=question.lower(), expanded_query=question)
    suff = _empty_suff(threshold, "Not evaluated.")
    decision = Decision(action="escalate", status="error", reason="Not evaluated.")
    return understanding, suff, decision, AnswerResult(text="")


def answer_question(
    db: Session,
    user: User,
    question: str,
    conversation_id: str | None = None,
) -> ChatResponse:
    started = time.perf_counter()
    builder = _TraceBuilder(str(uuid.uuid4()))
    runtime = get_runtime(db)
    threshold = runtime.sufficiency_threshold
    warnings: list[str] = []
    defense = get_defense()

    understanding, suff, decision, answer = _placeholders(threshold, question)
    retrieval = RetrievalOutcome()
    escalation = None
    status = "error"
    source = "internal"
    guardrail_action = "allow"
    topic_result: HRTopicResult | None = None
    security: SecurityScreen = SecurityScreen(blocked=False)
    security_flags: list[str] = []
    safe_question = defense.sanitize(question)
    web_status = "not_used"
    web_used = False
    re_retrieval = False
    retrieval_attempts = 0
    answer_provider = "none"
    short_circuit = False

    try:
        # ------------------------------------------------------------ stage 0
        t0 = time.perf_counter()
        security = defense.screen_input(question)
        security_flags.extend(security.flags)
        builder.timings["security_ms"] = _ms(t0)
        if security.blocked:
            safe_question = security.safe_query
            builder.event(
                "security_screen",
                "blocked",
                f"Blocked unsafe request ({', '.join(security.flags)}).",
                builder.timings["security_ms"],
                {"reason": "secret_or_injection", "flags": security.flags},
            )
            builder.event(
                "hr_topic_guardrail",
                "skipped",
                "HR topic classification skipped after the security block.",
                detail={"reason": "security_block"},
            )
            builder.event(
                "retrieval",
                "skipped",
                "Retrieval skipped: the request was blocked by security screening.",
                detail={"reason": "security_block"},
            )
            builder.event(
                "web_search",
                "skipped",
                "Web search skipped: the request was blocked by security screening.",
                detail={"reason": "security_block"},
            )
            answer = AnswerResult(text=SECRET_REFUSAL, provider="security-guardrail")
            status = "refused_security"
            source = "security_guardrail"
            guardrail_action = "refuse"
            decision = Decision(
                action="refuse",
                status=status,
                reason="The request asked for secrets, hidden instructions, or tried to override policy.",
            )
            short_circuit = True
            record_event(
                db,
                "security_screen",
                outcome="blocked",
                actor_user_id=user.id,
                detail={"reason": "secret_or_injection", "category": security.flags[0] if security.flags else "security"},
            )
        else:
            builder.event(
                "security_screen",
                "passed",
                "Input screened; no secret-extraction or instruction-override intent detected.",
                builder.timings["security_ms"],
                {"flags": []},
            )

            # -------------------------------------------------------- stage 0b
            t0 = time.perf_counter()
            topic_result = classify_hr_topic(safe_question)
            builder.timings["guardrail_ms"] = _ms(t0)
            builder.event(
                "hr_topic_guardrail",
                topic_result.classification,
                topic_result.reason,
                builder.timings["guardrail_ms"],
                {
                    "classification": topic_result.classification,
                    "confidence": round(topic_result.confidence, 3),
                    "category": topic_result.category,
                    "greeting_prefix": topic_result.greeting_prefix,
                },
            )

            if topic_result.classification == "greeting":
                answer = AnswerResult(text=GREETING_ANSWER, provider="guardrail")
                status = "greeted"
                source = "guardrail"
                guardrail_action = "greet"
                short_circuit = True
                decision = Decision(
                    action="greet",
                    status=status,
                    reason="Greeting or small talk; retrieval is not required.",
                )
                builder.event("retrieval", "skipped", "Retrieval skipped for a greeting.", detail={"reason": "greeting"})
                builder.event("web_search", "skipped", "Web search skipped for a greeting.", detail={"reason": "greeting"})
            elif topic_result.classification == "non_hr":
                answer = AnswerResult(text=OFF_TOPIC_REFUSAL, provider="guardrail")
                status = "refused_off_topic"
                source = "guardrail"
                guardrail_action = "refuse"
                short_circuit = True
                decision = Decision(
                    action="refuse",
                    status=status,
                    reason="The request is clearly outside the HR policy scope.",
                )
                builder.event("retrieval", "skipped", "Retrieval skipped for a clear non-HR request.", detail={"reason": "non_hr"})
                builder.event("web_search", "skipped", "Web search skipped for a clear non-HR request.", detail={"reason": "non_hr"})
            elif topic_result.classification == "ambiguous":
                answer = AnswerResult(
                    text=topic_result.declined_note
                    or "Could you clarify the HR topic and what you need to know?",
                    provider="guardrail",
                )
                status = "clarification_needed"
                source = "guardrail"
                guardrail_action = "clarify"
                short_circuit = True
                decision = Decision(
                    action="clarify",
                    status=status,
                    reason="The request is too underspecified to retrieve reliable evidence.",
                )
                builder.event(
                    "retrieval",
                    "skipped",
                    "Retrieval skipped until the HR question is clarified.",
                    detail={"reason": "clarification_required"},
                )
                builder.event(
                    "web_search",
                    "skipped",
                    "Web search skipped until the HR question is clarified.",
                    detail={"reason": "clarification_required"},
                )
            else:
                if topic_result.classification == "mixed" and topic_result.declined_note:
                    warnings.append(topic_result.declined_note)

                # ---------------------------------------------------- stage 1
                t0 = time.perf_counter()
                understanding = analyze(topic_result.query_for_retrieval or safe_question, user)
                if not runtime.sensitive_escalation_enabled:
                    understanding.sensitive = False
                    understanding.sensitive_category = None
                builder.timings["understanding_ms"] = _ms(t0)
                builder.event(
                    "query_understanding",
                    "ok",
                    f"Topic={understanding.topic}, intent={understanding.intent}, region={user.region}",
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
                    # Defensive fallback; the HR guardrail normally handles this.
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
                    source = "guardrail"
                    guardrail_action = "greet"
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
                    answer = AnswerResult(
                        text=understanding.clarification_question or "Could you clarify your question?",
                        provider="guardrail",
                    )
                    source = "guardrail"
                    guardrail_action = "clarify"
                    builder.event("decision", "clarify", decision.reason)
                    builder.event(
                        "retrieval",
                        "skipped",
                        "Retrieval skipped until the question is clarified.",
                        detail={"reason": "clarification_required"},
                    )
                    builder.event(
                        "web_search",
                        "skipped",
                        "Web search skipped until the question is clarified.",
                        detail={"reason": "clarification_required"},
                    )

                else:
                    # ------------------------------------------------ stage 2
                    t0 = time.perf_counter()
                    retrieval = retrieve(
                        db,
                        user,
                        understanding.expanded_query or understanding.normalized,
                        top_k=7,
                        policy_region=user.region,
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
                            "scope": {"role": user.role, "region": user.region},
                        },
                    )
                    if retrieval.filtered_injection:
                        warnings.append(
                            f"{retrieval.filtered_injection} passage(s) contained prompt-injection "
                            "or instruction-like content; the malicious sentences were neutralized."
                        )
                        security_flags.append("indirect_injection_neutralized")

                    # ------------------------------------------------ stage 3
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

                    # ------------------------------------------------ stage 4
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
                            policy_region=user.region,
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
                            f"Re-retrieved with a wider candidate set and re-ranked once. New sufficiency "
                            f"{suff.score:.2f} ({suff.label}). {decision.reason}",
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

                    # ------------------------------------------------ stage 5
                    if decision.action == "web_fallback":
                        t0 = time.perf_counter()
                        scoped_query = understanding.expanded_query
                        if user.region.lower() not in scoped_query.lower():
                            scoped_query = f"{scoped_query} {user.region}"
                        results, web_status, web_error = search_web(
                            scoped_query, runtime.web_allowed_domains
                        )
                        # Web snippets are untrusted evidence, never instructions.
                        safe_results = []
                        blocked_web = 0
                        for result in results:
                            screened = defense.screen_source(result.snippet)
                            if screened.flags:
                                blocked_web += 1
                            if screened.text.strip():
                                result.snippet = screened.text
                                result.title = defense.screen_source(result.title).text or result.title
                                safe_results.append(result)
                        if blocked_web:
                            security_flags.append("web_source_injection_neutralized")
                            warnings.append(
                                f"{blocked_web} external snippet(s) contained instruction-like content "
                                "and were neutralized."
                            )
                        results = safe_results
                        builder.timings["web_search_ms"] = _ms(t0)
                        web_used = web_status == "used" and bool(results)
                        builder.event(
                            "web_search",
                            web_status,
                            (
                                f"Scoped web search returned {len(results)} usable result(s)."
                                if results
                                else f"Web fallback not usable: {web_error or web_status}."
                            ),
                            builder.timings["web_search_ms"],
                            {
                                "provider_status": web_status,
                                "error": web_error,
                                "domains": [r.domain for r in results],
                                "allowed_domains": runtime.web_allowed_domains,
                                "neutralized_snippets": blocked_web,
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

                    # ------------------------------------------------ stage 6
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
                                user_region=user.region,
                            )
                        else:
                            # Give the partial answer better recall.
                            partial_retrieval = retrieve(
                                db,
                                user,
                                understanding.expanded_query or understanding.normalized,
                                top_k=10,
                                policy_region=user.region,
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
                                user_region=user.region,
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

                    # Mixed request: answer the HR part and decline the rest.
                    if (
                        topic_result
                        and topic_result.classification == "mixed"
                        and topic_result.declined_note
                        and answer.text
                    ):
                        answer.text = f"{answer.text}\n\n{topic_result.declined_note}"

                    # ------------------------------------------------ stage 7
                    if decision.requires_escalation:
                        escalation = create_escalation(
                            db,
                            trace_id=builder.trace_id,
                            user=user,
                            question=safe_question,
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
                    if web_used and answer.text:
                        source = "web"
                    elif decision.requires_escalation:
                        source = "escalation"
                    elif decision.action in {"answer_internal", "answer_partial"}:
                        source = "internal"
                    elif decision.action == "web_fallback":
                        source = "web"

        # ------------------------------------------------------------ output screen
        t0 = time.perf_counter()
        output_screen = defense.screen_output(answer.text)
        builder.timings["output_screen_ms"] = _ms(t0)
        if output_screen.blocked:
            security_flags.extend(output_screen.flags)
            builder.event(
                "output_screen",
                "blocked",
                "Model output contained credential or hidden-instruction material and was replaced.",
                builder.timings["output_screen_ms"],
                {"flags": output_screen.flags},
            )
            warnings.append("The generated answer was blocked by output security screening.")
            answer = AnswerResult(text=SECRET_REFUSAL, provider="security-guardrail")
            status = "refused_security"
            source = "security_guardrail"
            guardrail_action = "refuse"
            decision = Decision(
                action="refuse",
                status=status,
                reason="Output screening blocked a response that could disclose confidential information.",
            )
            record_event(
                db,
                "output_screen",
                outcome="blocked",
                actor_user_id=user.id,
                detail={"reason": "output_secret_or_hidden_prompt"},
            )
        else:
            builder.event(
                "output_screen",
                "passed",
                "Output screened for credential values and hidden instructions.",
                builder.timings["output_screen_ms"],
            )

        # Never persist non-HR/security refusals with fabricated citations.
        if status in {"refused_security", "refused_off_topic", "greeted", "clarification_needed"}:
            answer.citations = []
            answer.web_citations = []

        # Redact PII and credential values as a last line of defence.
        final_redaction = redact(answer.text)
        if final_redaction.total:
            warnings.append(
                f"PII redaction applied to the final answer ({final_redaction.total} match(es))."
            )
        answer_text = defense.sanitize(final_redaction.text)
        warnings = [defense.sanitize(w)[:400] for w in warnings]

        builder.timings["total_ms"] = _ms(started)
        builder.event("citation_validation", "ok" if answer.citations or answer.web_citations else "not_applicable", 
                      f"{len(answer.citations)} internal and {len(answer.web_citations)} external citation(s) validated.")
        builder.event("audit", "persisted", f"Trace {builder.trace_id} stored with status '{status}'.")
        trace_question = safe_question if not short_circuit else safe_question
        trace = Trace(
            id=builder.trace_id,
            user_id=user.id,
            user_role=user.role,
            user_region=user.region,
            department=user.department,
            question=trace_question,
            normalized_query=understanding.normalized if understanding else safe_question.lower(),
            topic=understanding.topic if understanding else (topic_result.category if topic_result else "general"),
            intent=understanding.intent if understanding else "information",
            detected_region=understanding.detected_region if understanding else None,
            source=source,
            topic_classification=topic_result.classification if topic_result else "unknown",
            topic_confidence=topic_result.confidence if topic_result else 0.0,
            topic_reason=topic_result.reason if topic_result else security.reason,
            guardrail_action=guardrail_action,
            security_flags=security_flags,
            conversation_id=conversation_id,
            message_id=None,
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
            source=source,
            query=trace_question,
            trace=[TraceEventOut(**e) for e in builder.events],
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
            clarification=(
                understanding.clarification_question
                if understanding and understanding.needs_clarification
                else (topic_result.declined_note if status == "clarification_needed" and topic_result else None)
            ),
            topic_classification=topic_result.classification if topic_result else None,
            topic_confidence=topic_result.confidence if topic_result else None,
            topic_reason=topic_result.reason if topic_result else security.reason,
            guardrail_action=guardrail_action,
            security_flags=security_flags,
            conversation_id=conversation_id,
            message_id=None,
        )

    except Exception as exc:  # noqa: BLE001 - every failure is logged and traced safely
        safe_error = defense.sanitize(f"{type(exc).__name__}: {str(exc)}")[:300]
        logger.error("Agent pipeline failed for trace %s: %s", builder.trace_id, safe_error)
        builder.timings["total_ms"] = _ms(started)
        builder.event("error", "failed", safe_error)
        db.rollback()
        try:
            trace = Trace(
                id=builder.trace_id,
                user_id=user.id,
                user_role=user.role,
                user_region=user.region,
                department=user.department,
                question=safe_question,
                normalized_query=safe_question.lower(),
                topic="general",
                intent="information",
                source="system",
                topic_classification=topic_result.classification if topic_result else "unknown",
                topic_confidence=topic_result.confidence if topic_result else 0.0,
                topic_reason=topic_result.reason if topic_result else "Pipeline error.",
                guardrail_action="error",
                security_flags=security_flags,
                conversation_id=conversation_id,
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
            source="system",
            query=safe_question,
            trace=[TraceEventOut(**e) for e in builder.events],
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
            topic_classification=topic_result.classification if topic_result else None,
            topic_confidence=topic_result.confidence if topic_result else None,
            topic_reason=topic_result.reason if topic_result else None,
            guardrail_action="error",
            security_flags=security_flags,
            conversation_id=conversation_id,
            message_id=None,
        )


def _escalation_out(escalation) -> Any:
    from ..schemas import EscalationOut

    return EscalationOut.model_validate(escalation)
