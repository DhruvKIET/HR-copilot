from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AuditEvent, User
from ..schemas import AuditEventOut
from ..services.security import require_permission

router = APIRouter(tags=["audit"])


@router.get("/audit", response_model=list[AuditEventOut])
def list_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    event_type: str | None = None,
    user: User = Depends(require_permission("audit.view")),
    db: Session = Depends(get_db),
) -> list[AuditEventOut]:
    """Security/audit log. Admin-only; detail fields are pre-sanitized."""
    query = select(AuditEvent).order_by(AuditEvent.created_at.desc())
    if event_type:
        query = query.where(AuditEvent.event_type == event_type)
    query = query.offset(offset).limit(limit)
    return [AuditEventOut.model_validate(row) for row in db.execute(query).scalars()]
