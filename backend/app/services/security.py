from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db import get_db
from ..models import User


def get_current_user(
    x_employee_id: str | None = Header(default=None, alias="X-Employee-Id"),
    db: Session = Depends(get_db),
) -> User:
    """Demo identity resolution.

    The client sends a *demo user id*; the server looks up role, region and
    tenure in the database. A caller can never assert its own role — this is
    the demo-only substitute for SSO/JWT claims.
    """
    employee_id = (x_employee_id or settings.demo_default_user_id).strip()
    user = db.get(User, employee_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Unknown demo employee id '{employee_id}'. Choose a seeded demo user.",
        )
    return user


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
    if user.role == "hr_admin":
        return True
    if trace.user_id == user.id:
        return True
    if user.role == "manager" and trace.user_region == user.region and trace.department == user.department:
        return True
    return False


def get_demo_users(db: Session) -> list[User]:
    return list(db.execute(select(User).order_by(User.id)).scalars())
