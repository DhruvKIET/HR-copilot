from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas import UserCreate, UserOut, UserUpdate
from ..services.auth import hash_password, normalize_email
from ..services.security import require_roles

router = APIRouter(tags=["users"])


def _can_assign(actor: User, role: str) -> bool:
    if actor.role == "ceo":
        return True
    if actor.role == "hr_admin":
        return role in {"employee", "admin", "hr_admin"}
    return False


@router.get("/users", response_model=list[UserOut])
def list_users(
    user: User = Depends(require_roles("hr_admin", "ceo")),
    db: Session = Depends(get_db),
) -> list[UserOut]:
    rows = db.execute(select(User).order_by(User.created_at, User.id)).scalars()
    return [UserOut.model_validate(row) for row in rows]


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    payload: UserCreate,
    user: User = Depends(require_roles("hr_admin", "ceo")),
    db: Session = Depends(get_db),
) -> UserOut:
    if not _can_assign(user, payload.role):
        raise HTTPException(status_code=403, detail="You cannot assign that role.")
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
    return UserOut.model_validate(row)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str,
    payload: UserUpdate,
    actor: User = Depends(require_roles("hr_admin", "ceo")),
    db: Session = Depends(get_db),
) -> UserOut:
    row = db.get(User, user_id)
    if row is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if row.id == actor.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")
    if payload.role is not None:
        if not _can_assign(actor, payload.role):
            raise HTTPException(status_code=403, detail="You cannot assign that role.")
        row.role = payload.role
    if payload.region is not None:
        row.region = payload.region
    if payload.department is not None:
        row.department = " ".join(payload.department.split())
    if payload.is_active is not None:
        row.is_active = payload.is_active
    db.commit()
    db.refresh(row)
    return UserOut.model_validate(row)
