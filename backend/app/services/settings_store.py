from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models import Setting

DEFAULTS: dict[str, Any] = {
    "sufficiency_threshold": settings.sufficiency_threshold,
    "min_coverage_for_answer": settings.min_coverage_for_answer,
    "web_allowed_domains": settings.web_domain_list,
    "sensitive_escalation_enabled": True,
    "pii_redaction_enabled": True,
}


@dataclass
class RuntimeConfig:
    sufficiency_threshold: float
    min_coverage_for_answer: float
    web_allowed_domains: list[str]
    sensitive_escalation_enabled: bool
    pii_redaction_enabled: bool


def ensure_settings(db: Session) -> None:
    existing = {row.key for row in db.execute(select(Setting)).scalars()}
    changed = False
    for key, value in DEFAULTS.items():
        if key not in existing:
            db.add(Setting(key=key, value={"value": value}))
            changed = True
    if changed:
        db.commit()


def get_value(db: Session, key: str, default: Any) -> Any:
    row = db.get(Setting, key)
    if row is None:
        return default
    return row.value.get("value", default) if isinstance(row.value, dict) else row.value


def get_runtime(db: Session) -> RuntimeConfig:
    ensure_settings(db)
    return RuntimeConfig(
        sufficiency_threshold=float(get_value(db, "sufficiency_threshold", DEFAULTS["sufficiency_threshold"])),
        min_coverage_for_answer=float(get_value(db, "min_coverage_for_answer", DEFAULTS["min_coverage_for_answer"])),
        web_allowed_domains=list(get_value(db, "web_allowed_domains", DEFAULTS["web_allowed_domains"]) or []),
        sensitive_escalation_enabled=bool(get_value(db, "sensitive_escalation_enabled", DEFAULTS["sensitive_escalation_enabled"])),
        pii_redaction_enabled=bool(get_value(db, "pii_redaction_enabled", DEFAULTS["pii_redaction_enabled"])),
    )


def update_settings(db: Session, patch: dict[str, Any]) -> RuntimeConfig:
    ensure_settings(db)
    for key, value in patch.items():
        if key not in DEFAULTS or value is None:
            continue
        row = db.get(Setting, key)
        if row is None:
            db.add(Setting(key=key, value={"value": value}))
        else:
            row.value = {"value": value}
    db.commit()
    return get_runtime(db)
