"""Safe security/audit event recording.

Only operational metadata is stored. Passwords, bearer tokens, API keys,
prompts and raw malicious payloads must never reach this table.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditEvent
from .redaction import redact

_SAFE_KEYS = {
    "role",
    "previous_role",
    "target_user_id",
    "target_email_present",
    "reason",
    "category",
    "status",
    "count",
    "document_id",
    "conversation_id",
    "trace_id",
    "retry_after",
    "classification",
    "action",
}


def _clean_detail(detail: dict[str, Any] | None) -> dict[str, Any]:
    if not detail:
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in detail.items():
        if key not in _SAFE_KEYS:
            continue
        if isinstance(value, str):
            cleaned[key] = redact(value).text[:240]
        elif isinstance(value, (int, float, bool)) or value is None:
            cleaned[key] = value
        elif isinstance(value, list):
            cleaned[key] = [str(item)[:80] for item in value[:10]]
        else:
            cleaned[key] = str(value)[:120]
    return cleaned


def record_event(
    db: Session,
    event_type: str,
    *,
    outcome: str = "ok",
    actor_user_id: str | None = None,
    detail: dict[str, Any] | None = None,
    commit: bool = True,
) -> AuditEvent:
    event = AuditEvent(
        id=str(uuid.uuid4()),
        actor_user_id=actor_user_id,
        event_type=event_type[:64],
        outcome=outcome[:24],
        detail=_clean_detail(detail),
    )
    db.add(event)
    if commit:
        try:
            db.commit()
        except Exception:  # pragma: no cover - auditing must not break the request
            db.rollback()
    return event
