from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db import get_db
from ..models import AuthSession, User, utcnow
from .auth import hash_token


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def get_current_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_employee_id: str | None = Header(default=None, alias="X-Employee-Id"),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authenticated user from an opaque bearer session.

    ``X-Employee-Id`` is an explicit, opt-in test/demo fallback. It is disabled
    by default and must never be enabled on a public deployment.
    """
    token = _bearer_token(authorization)
    if token:
        session = db.get(AuthSession, hash_token(token))
        if session is None or session.expires_at < utcnow():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Session expired or invalid. Please sign in again.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = db.get(User, session.user_id)
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="This account is inactive or no longer exists.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return user

    if settings.allow_demo_identity_header:
        employee_id = (x_employee_id or settings.demo_default_user_id).strip()
        user = db.get(User, employee_id)
        if user is None or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Unknown demo employee id '{employee_id}'. Choose a seeded demo user.",
            )
        return user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_roles(*roles: str):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires one of: {', '.join(roles)}.",
            )
        return user

    return dependency


def can_view_trace(user: User, trace) -> bool:
    if user.role in {"hr_admin", "ceo"}:
        return True
    if trace.user_id == user.id:
        return True
    if user.role == "admin" and trace.user_region == user.region and trace.department == user.department:
        return True
    return False


def get_demo_users(db: Session) -> list[User]:
    return list(db.execute(select(User).order_by(User.id)).scalars())
