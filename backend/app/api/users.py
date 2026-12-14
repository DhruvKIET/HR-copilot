from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas import UserCreate, UserOut, UserUpdate
from ..services.audit import record_event
from ..services.auth import hash_password, normalize_email
from ..services.security import require_permission

router = APIRouter(tags=["users"])


def _active_admin_count(db: Session, excluding: str | None = None) -> int:
    query = select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True))
    if excluding:
        query = query.where(User.id != excluding)
    return int(db.execute(query).scalar_one() or 0)


@router.get("/users", response_model=list[UserOut])
def list_users(
    user: User = Depends(require_permission("users.view")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    query = select(User).order_by(User.created_at, User.id)
    # HR can see the employee directory but not privileged accounts.
    if user.role == "hr_admin":
        query = query.where(User.role == "employee")
    rows = db.execute(query).scalars()
    return [UserOut.model_validate(row) for row in rows]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreate,
    actor: User = Depends(require_permission("users.create")),
    db: Session = Depends(get_db),
) -> UserOut:
    if actor.role == "hr_admin" and payload.role != "employee":
        raise HTTPException(
            status_code=403,
            detail="HR Admins can only add Employee accounts.",
        )
    email = normalize_email(payload.email)
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    row = User(
        id=f"u-{uuid.uuid4().hex[:10]}",
        name=payload.name,
        email=email,
        password_hash=hash_password(payload.password),
        is_active=True,
        role=payload.role,
        region=payload.region,
        department=payload.department,
        tenure_months=payload.tenure_months,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    record_event(
        db,
        "user.create",
        outcome="ok",
        actor_user_id=actor.id,
        detail={"target_user_id": row.id, "role": row.role, "target_email_present": True},
    )
    return UserOut.model_validate(row)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    payload: UserUpdate,
    actor: User = Depends(require_permission("users.manage")),
    db: Session = Depends(get_db),
) -> UserOut:
    row = db.get(User, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="User not found.")

    changing_own_role = row.id == actor.id and payload.role is not None and payload.role != row.role
    if changing_own_role:
        raise HTTPException(status_code=400, detail="You cannot change your own role.")
    if row.id == actor.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")

    losing_admin = row.role == "admin" and (
        payload.role is not None and payload.role != "admin"
    )
    deactivating_admin = row.role == "admin" and payload.is_active is False
    if (losing_admin or deactivating_admin) and _active_admin_count(db, excluding=row.id) == 0:
        raise HTTPException(
            status_code=400,
            detail="At least one active Admin account must remain.",
        )

    previous_role = row.role
    if payload.role is not None:
        row.role = payload.role
    if payload.region is not None:
        row.region = payload.region
    if payload.department is not None:
        row.department = " ".join(payload.department.split())
    if payload.is_active is not None:
        row.is_active = payload.is_active
    db.commit()
    db.refresh(row)

    record_event(
        db,
        "user.update",
        outcome="ok",
        actor_user_id=actor.id,
        detail={
            "target_user_id": row.id,
            "role": row.role,
            "previous_role": previous_role,
            "status": "active" if row.is_active else "inactive",
        },
    )
    return UserOut.model_validate(row)
