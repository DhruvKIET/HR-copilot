"""One-time privileged account bootstrap.

Set ``BOOTSTRAP_ADMIN_EMAIL`` / ``BOOTSTRAP_ADMIN_PASSWORD`` (and optionally the
HR equivalents) for the first start, then remove them from the environment.
Existing accounts are never modified, so this is safe to leave configured.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models import User
from .auth import hash_password, normalize_email

logger = logging.getLogger("hr_copilot.bootstrap")


def _ensure(
    db: Session,
    *,
    email: str,
    password: str,
    name: str,
    role: str,
) -> str | None:
    email = normalize_email(email)
    if not email or not password:
        return None
    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        return None
    user = User(
        id=f"u-{uuid.uuid4().hex[:10]}",
        name=name or f"Bootstrap {role}",
        email=email,
        password_hash=hash_password(password),
        is_active=True,
        role=role,
        region="GLOBAL",
        department="Executive Office" if role in {"admin", "ceo"} else "People Ops",
        tenure_months=0,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info("Bootstrap %s account created.", role)
    return user.id


def ensure_bootstrap_users(db: Session) -> list[str]:
    created: list[str] = []
    for email, password, name, role in (
        (
            settings.bootstrap_admin_email,
            settings.bootstrap_admin_password,
            settings.bootstrap_admin_name,
            "admin",
        ),
        (
            settings.bootstrap_hr_email,
            settings.bootstrap_hr_password,
            settings.bootstrap_hr_name,
            "hr_admin",
        ),
    ):
        user_id = _ensure(db, email=email, password=password, name=name, role=role)
        if user_id:
            created.append(user_id)
    return created


if __name__ == "__main__":  # pragma: no cover - operational entry point
    logging.basicConfig(level=logging.INFO)
    from ..db import SessionLocal, init_db

    init_db()
    with SessionLocal() as session:
        created_ids = ensure_bootstrap_users(session)
    print(f"Bootstrap complete: {len(created_ids)} account(s) created.")

