from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db import get_db
from ..models import User
from ..schemas import LoginRequest, RegisterRequest, TokenOut, UserOut
from ..services.auth import (
    create_session,
    delete_session,
    hash_password,
    normalize_email,
    verify_password,
)
from ..services.security import get_current_user

router = APIRouter(prefix="/auth", tags=["auth"])


def _token_out(token: str, user: User) -> TokenOut:
    return TokenOut(
        access_token=token,
        expires_in=int(settings.auth_session_hours * 3600),
        user=UserOut.model_validate(user),
    )


@router.post("/login", response_model=TokenOut)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenOut:
    user = db.execute(
        select(User).where(User.email == normalize_email(payload.email))
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email or password is incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact HR or an administrator.",
        )
    token, _ = create_session(db, user)
    return _token_out(token, user)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenOut:
    if not settings.allow_self_registration:
        raise HTTPException(status_code=403, detail="Self-registration is disabled.")
    email = normalize_email(payload.email)
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = User(
        id=f"u-{uuid.uuid4().hex[:10]}",
        name=payload.name,
        email=email,
        password_hash=hash_password(payload.password),
        is_active=True,
        role="employee",
        region=payload.region,
        department=payload.department,
        tenure_months=0,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token, _ = create_session(db, user)
    return _token_out(token, user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/logout")
def logout(
    authorization: str | None = Header(default=None, alias="Authorization"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token.strip():
            delete_session(db, token.strip())
    return {"ok": True}
