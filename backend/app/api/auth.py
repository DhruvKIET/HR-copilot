from __future__ import annotations

import hmac
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db import get_db
from ..models import User
from ..schemas import LoginRequest, RegisterRequest, TokenOut, UserOut
from ..services.audit import record_event
from ..services.auth import (
    create_session,
    delete_session,
    hash_password,
    login_retry_after,
    normalize_email,
    new_csrf_token,
    password_needs_rehash,
    rate_limit_key,
    record_login_failure,
    reset_login_failures,
    verify_dummy_password,
    verify_password,
)
from ..services.security import get_current_user

router = APIRouter(prefix="/auth", tags=["auth"])

SESSION_COOKIE = settings.session_cookie_name
CSRF_COOKIE = settings.csrf_cookie_name


def _client_key(request: Request, email: str) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    client = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "")
    return rate_limit_key(email, client)


def _set_session_cookies(response: Response, token: str, csrf: str) -> None:
    max_age = int(settings.auth_session_hours * 3600)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    # The CSRF cookie is intentionally readable by the SPA so it can echo the
    # value in the X-CSRF-Token header (double-submit pattern). It is not a
    # credential on its own.
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        max_age=max_age,
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def _token_out(token: str, csrf: str, user: User) -> TokenOut:
    return TokenOut(
        access_token=token,
        expires_in=int(settings.auth_session_hours * 3600),
        user=UserOut.model_validate(user),
        csrf_token=csrf,
    )


@router.post("/login", response_model=TokenOut)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    auth_mode: str | None = Header(default=None, alias="X-Auth-Mode"),
    db: Session = Depends(get_db),
) -> TokenOut:
    """Create a server-side session and set HttpOnly session + CSRF cookies.

    The bearer token is only returned when the caller explicitly asks for it
    (``X-Auth-Mode: bearer``) so browser JavaScript never receives a credential.
    """
    email = normalize_email(payload.email)
    key = _client_key(request, email)

    retry_after = login_retry_after(key)
    if retry_after:
        record_event(
            db,
            "auth.login",
            outcome="rate_limited",
            detail={"retry_after": retry_after, "target_email_present": True},
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many sign-in attempts. Please wait and try again.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        verify_dummy_password(payload.password)
        locked = record_login_failure(key)
        record_event(
            db,
            "auth.login",
            outcome="failed",
            detail={"reason": "invalid_credentials", "target_email_present": True},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email or password is incorrect.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not verify_password(payload.password, user.password_hash):
        locked = record_login_failure(key)
        record_event(
            db,
            "auth.login",
            outcome="failed",
            actor_user_id=user.id,
            detail={"reason": "invalid_credentials"},
        )
        headers = {"WWW-Authenticate": "Bearer"}
        if locked:
            headers["Retry-After"] = str(locked)
            record_event(
                db,
                "auth.login",
                outcome="rate_limited",
                actor_user_id=user.id,
                detail={"retry_after": locked},
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many sign-in attempts. Please wait and try again.",
                headers=headers,
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email or password is incorrect.",
            headers=headers,
        )

    if not user.is_active:
        record_event(
            db,
            "auth.login",
            outcome="blocked",
            actor_user_id=user.id,
            detail={"reason": "inactive_account"},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated. Contact HR or an administrator.",
        )

    # Opportunistically upgrade legacy PBKDF2 hashes to bcrypt on login.
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        db.commit()
        db.refresh(user)

    reset_login_failures(key)
    token, _ = create_session(db, user)
    csrf = new_csrf_token()
    _set_session_cookies(response, token, csrf)
    record_event(db, "auth.login", outcome="ok", actor_user_id=user.id, detail={"role": user.role})
    return _token_out(token if auth_mode == "bearer" else "", csrf, user)


@router.post("/register", response_model=TokenOut, status_code=201)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    auth_mode: str | None = Header(default=None, alias="X-Auth-Mode"),
    db: Session = Depends(get_db),
) -> TokenOut:
    if not settings.allow_self_registration:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is disabled. Ask an administrator to create your account.",
        )
    required_invite = settings.registration_invite_code.strip()
    if required_invite and not hmac.compare_digest(payload.invite_code or "", required_invite):
        record_event(
            db,
            "auth.register",
            outcome="denied",
            detail={"reason": "invalid_or_missing_invite_code"},
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A valid invite code is required to create an account.",
        )
    email = normalize_email(payload.email)
    if db.execute(select(User).where(User.email == email)).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    # Self-registration can only ever create an Employee. Role elevation is an
    # administrator action.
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
    csrf = new_csrf_token()
    _set_session_cookies(response, token, csrf)
    record_event(db, "auth.register", outcome="ok", actor_user_id=user.id, detail={"role": "employee"})
    return _token_out(token if auth_mode == "bearer" else "", csrf, user)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.post("/logout")
def logout(
    response: Response,
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    token = None
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            token = value.strip()
    if token is None:
        token = request.cookies.get(SESSION_COOKIE)
    if token:
        delete_session(db, token)
    _clear_session_cookies(response)
    record_event(db, "auth.logout", outcome="ok", actor_user_id=user.id)
    return {"ok": True}
