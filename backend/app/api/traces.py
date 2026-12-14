from __future__ import annotations

from datetime import date, datetime, time

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Escalation, Trace, User
from ..schemas import (
    AuditSummaryOut,
    FeedbackOut,
    FeedbackRequest,
    TraceListItem,
    TraceOut,
    TraceSummaryOut,
)
from ..services.escalation import escalation_counts
from ..services.security import can_view_trace, get_current_user

router = APIRouter(tags=["traces"])


def _scope(query, user: User):
    if user.role in {"hr_admin", "ceo"}:
        return query
    if user.role == "admin":
        return query.where(
            or_(
                Trace.user_id == user.id,
                (Trace.user_region == user.region) & (Trace.department == user.department),
            )
        )
    return query.where(Trace.user_id == user.id)


@router.get("/traces", response_model=list[TraceListItem])
def list_traces(
    status: str | None = None,
    decision: str | None = None,
    role: str | None = None,
    region: str | None = None,
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TraceListItem]:
    query = _scope(select(Trace), user)
    if status:
        query = query.where(Trace.status == status)
    if decision:
        query = query.where(Trace.decision == decision)
    if role:
        query = query.where(Trace.user_role == role)
    if region:
        query = query.where(Trace.user_region == region)
    if start:
        query = query.where(Trace.created_at >= datetime.combine(start, time.min))
    if end:
        query = query.where(Trace.created_at <= datetime.combine(end, time.max))
    query = query.order_by(Trace.created_at.desc()).offset(offset).limit(limit)

    return [
        TraceListItem(
            id=row.id,
            created_at=row.created_at,
            user_id=row.user_id,
            user_role=row.user_role,
            user_region=row.user_region,
            question=row.question,
            topic=row.topic,
            status=row.status,
            decision=row.decision,
            sufficiency_score=row.sufficiency_score,
            threshold_used=row.threshold_used,
            web_used=row.web_used,
            escalation_id=row.escalation_id,
            latency_ms=row.latency_ms,
        )
        for row in db.execute(query).scalars()
    ]


@router.get("/traces/summary", response_model=AuditSummaryOut)
def trace_summary(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> AuditSummaryOut:
    rows = list(db.execute(_scope(select(Trace), user)).scalars())
    total = len(rows)
    counts = {
        "answered_internal": 0,
        "answered_partial": 0,
        "answered_web": 0,
        "needs_hr_review": 0,
        "insufficient_evidence": 0,
        "error": 0,
    }
    web_assisted = 0
    suff_total = 0.0
    latency_total = 0.0
    for row in rows:
        counts[row.status] = counts.get(row.status, 0) + 1
        web_assisted += 1 if row.web_used else 0
        suff_total += row.sufficiency_score
        latency_total += row.latency_ms

    summary = TraceSummaryOut(
        total=total,
        answered_internal=counts["answered_internal"],
        answered_partial=counts["answered_partial"],
        answered_web=counts["answered_web"],
        needs_hr_review=counts["needs_hr_review"],
        insufficient_evidence=counts["insufficient_evidence"],
        error=counts["error"],
        web_assisted=web_assisted,
        avg_sufficiency=round(suff_total / total, 4) if total else 0.0,
        avg_latency_ms=round(latency_total / total, 1) if total else 0.0,
    )
    escalations = escalation_counts(db) if user.role in {"hr_admin", "ceo"} else {}
    return AuditSummaryOut(traces=summary, escalations=escalations)


@router.get("/traces/{trace_id}", response_model=TraceOut)
def get_trace(
    trace_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TraceOut:
    trace = db.get(Trace, trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found.")
    if not can_view_trace(user, trace):
        raise HTTPException(status_code=403, detail="You are not authorized to view this trace.")
    return TraceOut.model_validate(trace)


@router.post("/feedback", response_model=FeedbackOut)
def submit_feedback(
    payload: FeedbackRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FeedbackOut:
    trace = db.get(Trace, payload.trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace not found.")
    if trace.user_id != user.id and user.role != "hr_admin":
        raise HTTPException(status_code=403, detail="You can only rate your own answers.")
    trace.feedback_helpful = payload.helpful
    trace.feedback_comment = payload.comment
    db.commit()
    return FeedbackOut(ok=True, trace_id=trace.id)
