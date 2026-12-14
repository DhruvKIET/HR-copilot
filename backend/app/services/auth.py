from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models import AuthSession, User, utcnow

try:  # Prefer a maintained adaptive hashing library (bcrypt).
    import bcrypt as _bcrypt
except Exception:  # pragma: no cover - exercised only when bcrypt is absent
    _bcrypt = None

PASSWORD_ITERATIONS = 310_000
DEMO_PASSWORD = "Demo@1234"


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _pbkdf2_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return (
        f"pbkdf2_sha256${PASSWORD_ITERATIONS}$"
        f"{_b64encode(salt)}${_b64encode(digest)}"
    )


def hash_password(password: str) -> str:
    """Hash a password with bcrypt (preferred) or PBKDF2-SHA256 fallback.

    bcrypt is a maintained adaptive hashing library. The PBKDF2 branch exists
    only so the app still boots if the optional package is unavailable; it is
    not used for new hashes when bcrypt is installed.
    """
    if _bcrypt is not None:
        return "bcrypt$" + _bcrypt.hashpw(
            password.encode("utf-8"), _bcrypt.gensalt(rounds=12)
        ).decode("ascii")
    return _pbkdf2_hash(password)


def _verify_pbkdf2(password: str, stored: str) -> bool:
    try:
        algorithm, iterations_text, salt_text, digest_text = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        salt = _b64decode(salt_text)
        expected = _b64decode(digest_text)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(actual, expected)


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    if stored.startswith("bcrypt$"):
        if _bcrypt is None:
            return False
        try:
            return _bcrypt.checkpw(
                password.encode("utf-8"), stored[len("bcrypt$") :].encode("ascii")
            )
        except (ValueError, TypeError):
            return False
    return _verify_pbkdf2(password, stored)


def password_needs_rehash(stored: str | None) -> bool:
    if not stored:
        return True
    if stored.startswith("pbkdf2_sha256$"):
        return True
    return not stored.startswith("bcrypt$")


_DUMMY_HASH = hash_password("not-a-real-password-please-ignore")


def verify_dummy_password(password: str) -> None:
    """Burn comparable CPU time when an account does not exist."""
    verify_password(password, _DUMMY_HASH)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(db: Session, user: User) -> tuple[str, AuthSession]:
    now = utcnow()
    db.execute(delete(AuthSession).where(AuthSession.expires_at < now))
    token = secrets.token_urlsafe(32)
    session = AuthSession(
        token_hash=hash_token(token),
        user_id=user.id,
        created_at=now,
        expires_at=now + timedelta(hours=settings.auth_session_hours),
    )
    db.add(session)
    user.last_login_at = now
    db.commit()
    db.refresh(user)
    return token, session


def delete_session(db: Session, token: str) -> None:
    db.execute(delete(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    db.commit()


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


# --------------------------------------------------------------------- lockout
# In-process sliding-window rate limiting. This is deliberately simple and
# dependency-free; a multi-process deployment should back it with Redis or the
# database. It never stores raw email addresses (only a salted hash).
_FAILURES: dict[str, deque[float]] = defaultdict(deque)
_LOCKED_UNTIL: dict[str, float] = {}
_LOCK = threading.Lock()


def rate_limit_key(email: str, client: str = "") -> str:
    material = f"{normalize_email(email)}|{client}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _prune(key: str, now: float) -> None:
    window = max(1, settings.login_attempt_window_seconds)
    bucket = _FAILURES[key]
    while bucket and now - bucket[0] > window:
        bucket.popleft()


def login_retry_after(key: str) -> int:
    """Return seconds until login is allowed again, or 0 if allowed."""
    now = time.monotonic()
    with _LOCK:
        until = _LOCKED_UNTIL.get(key)
        if until and until > now:
            return int(until - now) + 1
        if until:
            _LOCKED_UNTIL.pop(key, None)
        _prune(key, now)
        return 0


def record_login_failure(key: str) -> int:
    """Record a failure and return seconds of lockout (0 when not locked)."""
    now = time.monotonic()
    with _LOCK:
        _prune(key, now)
        _FAILURES[key].append(now)
        if len(_FAILURES[key]) >= max(1, settings.login_max_attempts):
            _LOCKED_UNTIL[key] = now + max(1, settings.login_lockout_seconds)
            _FAILURES[key].clear()
            return int(settings.login_lockout_seconds)
        return 0


def reset_login_failures(key: str) -> None:
    with _LOCK:
        _FAILURES.pop(key, None)
        _LOCKED_UNTIL.pop(key, None)


def reset_all_rate_limits() -> None:
    with _LOCK:
        _FAILURES.clear()
        _LOCKED_UNTIL.clear()
