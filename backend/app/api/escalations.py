from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Escalation, User
from ..schemas import EscalationOut, EscalationUpdate
from ..services.audit import record_event
from ..services.escalation import list_escalations, update_escalation
from ..services.security import require_permission

router = APIRouter(tags=["escalations"])


@router.get("/escalations", response_model=list[EscalationOut])
def get_escalations(
    status: str | None = None,
    user: User = Depends(require_permission("escalations.view")),
    db: Session = Depends(get_db),
) -> list[EscalationOut]:
    return [EscalationOut.model_validate(item) for item in list_escalations(db, status)]


@router.patch("/escalations/{escalation_id}", response_model=EscalationOut)
def patch_escalation(
    escalation_id: str,
    payload: EscalationUpdate,
    user: User = Depends(require_permission("escalations.manage")),
    db: Session = Depends(get_db),
) -> EscalationOut:
    escalation = db.get(Escalation, escalation_id)
    if escalation is None:
        raise HTTPException(status_code=404, detail="Escalation not found.")
    item = update_escalation(
        db,
        escalation,
        status=payload.status,
        resolution_note=payload.resolution_note,
        assigned_to=payload.assigned_to or user.name,
    )
    record_event(
        db,
        "escalation.update",
        outcome="ok",
        actor_user_id=user.id,
        detail={"status": item.status, "category": item.category},
    )
    return EscalationOut.model_validate(item)
