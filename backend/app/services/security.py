from __future__ import annotations

import hmac

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db import get_db
from ..models import AuthSession, User, utcnow
from .auth import hash_token
from .rbac import can_view_trace, has_permission

__all__ = [
    "get_current_user",
    "require_roles",
    "require_permission",
    "can_view_trace",
]

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def _enforce_csrf(request: Request) -> None:
    """Double-submit CSRF check for cookie-authenticated state changes."""
    if request.method.upper() not in _UNSAFE_METHODS:
        return
    cookie = request.cookies.get(settings.csrf_cookie_name, "")
    header = request.headers.get(settings.csrf_header_name, "")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Security check failed. Refresh the page and try again.",
        )


def _session_token(request: Request, authorization: str | None) -> tuple[str | None, bool]:
    """Return (token, came_from_cookie). Bearer takes precedence."""
    bearer = _bearer_token(authorization)
    if bearer:
        return bearer, False
    cookie = request.cookies.get(settings.session_cookie_name)
    if cookie:
        return cookie, True
    return None, False


def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    x_employee_id: str | None = Header(default=None, alias="X-Employee-Id"),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authenticated user from an opaque server-side session.

    Browser sessions use an HttpOnly cookie. API clients may use a bearer token
    returned by login. ``X-Employee-Id`` is an explicit, opt-in test/demo
    fallback and is disabled by default.
    """
    token, from_cookie = _session_token(request, authorization)
    if token:
        if from_cookie:
            _enforce_csrf(request)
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
                detail="You do not have permission to perform this action.",
            )
        return user

    return dependency


def require_permission(permission: str):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return user

    return dependency
