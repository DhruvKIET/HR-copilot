from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db import get_db
from ..models import User
from ..schemas import ProviderStatus, SettingsOut, SettingsUpdate
from ..services.embeddings import embedder_warnings, get_embedder
from ..services.llm import get_llm
from ..services.audit import record_event
from ..services.security import require_permission
from ..services.settings_store import get_runtime, update_settings
from ..services.web_search import get_web_provider

router = APIRouter(tags=["settings"])

DEMO_NOTICE = "Synthetic demo content — not a real employer policy."


def _provider_statuses() -> list[ProviderStatus]:
    llm = get_llm()
    embedder = get_embedder()
    web = get_web_provider()

    llm_detail = (
        f"provider={settings.llm_provider}, model={settings.llm_model}"
        if settings.llm_provider != "demo"
        else "Deterministic extractive answerer (no paid LLM required)"
    )
    if settings.llm_provider == "openai" and not settings.openai_api_key:
        llm_detail += " — OPENAI_API_KEY missing"
        if settings.grok_api_key:
            llm_detail += ", Grok fallback active"
        else:
            llm_detail += ", using extractive fallback"
    if settings.llm_provider == "openai" and not settings.grok_api_key:
        llm_detail += " — GROK_API_KEY missing, Grok fallback unavailable"

    embedding_detail = f"{embedder.name} (dim {embedder.dim})"
    if embedder_warnings():
        embedding_detail += " — " + "; ".join(embedder_warnings())

    web_detail = (
        f"provider={web.name}"
        if web.available
        else "No web provider configured; fallback reports unavailable and escalates"
    )

    return [
        ProviderStatus(
            name="LLM / answer generation",
            configured=llm.available,
            detail=llm_detail,
            mode="live" if llm.available else "demo",
        ),
        ProviderStatus(
            name="Embeddings",
            configured=True,
            detail=embedding_detail,
            mode="live" if settings.embedding_provider != "local" else "demo",
        ),
        ProviderStatus(
            name="Hybrid retrieval",
            configured=True,
            detail="BM25 (in-process) + SQLite vector index with RRF fusion",
            mode="live",
        ),
        ProviderStatus(
            name="Web search fallback",
            configured=web.available,
            detail=web_detail,
            mode="live" if web.available else "demo",
        ),
        ProviderStatus(
            name="Database",
            configured=True,
            detail=settings.resolved_database_url.split("///")[0] + " (local demo store)",
            mode="live",
        ),
    ]


@router.get("/settings", response_model=SettingsOut)
def get_settings_endpoint(
    user: User = Depends(require_permission("settings.manage")),
    db: Session = Depends(get_db),
) -> SettingsOut:
    runtime = get_runtime(db)
    return SettingsOut(
        sufficiency_threshold=runtime.sufficiency_threshold,
        min_coverage_for_answer=runtime.min_coverage_for_answer,
        web_allowed_domains=runtime.web_allowed_domains,
        sensitive_escalation_enabled=runtime.sensitive_escalation_enabled,
        pii_redaction_enabled=runtime.pii_redaction_enabled,
        providers=_provider_statuses(),
        demo_mode=settings.llm_provider == "demo",
        demo_notice=DEMO_NOTICE,
        note=(
            "The sufficiency score is a transparent heuristic (coverage/confidence/authority), not a "
            "calibrated probability. Answers below the threshold are never returned directly."
        ),
    )


@router.patch("/settings", response_model=SettingsOut)
def patch_settings(
    payload: SettingsUpdate,
    user: User = Depends(require_permission("settings.manage")),
    db: Session = Depends(get_db),
) -> SettingsOut:
    patch = payload.model_dump(exclude_none=True)
    if "web_allowed_domains" in patch:
        domains = []
        for value in patch["web_allowed_domains"]:
            cleaned = value.strip().lower().lstrip(".")
            if not cleaned or "/" in cleaned or " " in cleaned:
                raise HTTPException(status_code=400, detail=f"Invalid domain '{value}'.")
            domains.append(cleaned)
        patch["web_allowed_domains"] = domains

    update_settings(db, patch)
    record_event(
        db,
        "settings.update",
        outcome="ok",
        actor_user_id=user.id,
        detail={"count": len(patch)},
    )
    return get_settings_endpoint(user=user, db=db)
