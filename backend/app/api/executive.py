from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Document, Escalation, Trace, User, utcnow
from ..schemas import ExecutiveSummaryOut
from ..services.security import require_permission

router = APIRouter(tags=["executive"])

_ANSWERED = {"answered_internal", "answered_partial", "answered_web", "answered_generic"}
_ESCALATED = {"needs_hr_review", "insufficient_evidence"}
_REFUSED = {"refused_security", "refused_off_topic"}


@router.get("/executive/summary", response_model=ExecutiveSummaryOut)
def executive_summary(
    user: User = Depends(require_permission("executive.view")),
    db: Session = Depends(get_db),
) -> ExecutiveSummaryOut:
    """Read-only aggregate dashboard for the CEO role.

    Deliberately returns counts and averages only: no employee identifiers,
    questions, conversation ids, case notes or document text.
    """
    traces = list(db.execute(select(Trace)).scalars())
    total = len(traces)
    status_counts = Counter(row.status for row in traces)
    topic_counts = Counter(row.topic or "general" for row in traces)
    answered = sum(count for status, count in status_counts.items() if status in _ANSWERED)
    escalated = sum(count for status, count in status_counts.items() if status in _ESCALATED)
    refused = sum(count for status, count in status_counts.items() if status in _REFUSED)
    other = max(0, total - answered - escalated - refused)

    escalations = list(db.execute(select(Escalation)).scalars())
    active_documents = int(
        db.execute(
            select(func.count(Document.id)).where(Document.status == "active")
        ).scalar_one()
        or 0
    )
    active_users = int(
        db.execute(select(func.count(User.id)).where(User.is_active.is_(True))).scalar_one()
        or 0
    )

    return ExecutiveSummaryOut(
        generated_at=utcnow(),
        total_questions=total,
        answered=answered,
        escalated=escalated,
        refused=refused,
        other=other,
        answered_rate=round(answered / total, 4) if total else 0.0,
        avg_sufficiency=(
            round(sum(row.sufficiency_score for row in traces) / total, 4) if total else 0.0
        ),
        avg_latency_ms=(
            round(sum(row.latency_ms for row in traces) / total, 1) if total else 0.0
        ),
        by_status=dict(status_counts),
        by_topic=dict(topic_counts),
        escalations_by_category=dict(Counter(row.category for row in escalations)),
        escalations_by_status=dict(Counter(row.status for row in escalations)),
        active_documents=active_documents,
        active_users=active_users,
    )
