from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Escalation, User


def create_escalation(
    db: Session,
    *,
    trace_id: str,
    user: User,
    question: str,
    reason: str,
    category: str,
) -> Escalation:
    item = Escalation(
        id=str(uuid.uuid4()),
        trace_id=trace_id,
        user_id=user.id,
        question=question,
        reason=reason,
        category=category,
        status="pending",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def list_escalations(db: Session, status: str | None = None) -> list[Escalation]:
    stmt = select(Escalation).order_by(Escalation.created_at.desc())
    if status:
        stmt = stmt.where(Escalation.status == status)
    return list(db.execute(stmt).scalars())


def update_escalation(
    db: Session,
    escalation: Escalation,
    *,
    status: str,
    resolution_note: str | None,
    assigned_to: str | None,
) -> Escalation:
    escalation.status = status
    if resolution_note is not None:
        escalation.resolution_note = resolution_note
    if assigned_to is not None:
        escalation.assigned_to = assigned_to
    db.commit()
    db.refresh(escalation)
    return escalation


def escalation_counts(db: Session) -> dict[str, int]:
    counts = {"pending": 0, "in_review": 0, "resolved": 0}
    for item in db.execute(select(Escalation)).scalars():
        counts[item.status] = counts.get(item.status, 0) + 1
    return counts
