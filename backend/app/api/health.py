from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__
from ..core.config import settings
from ..db import get_db
from ..models import Chunk, Document, User
from ..schemas import HealthOut
from ..services.embeddings import embedder_warnings, get_embedder
from ..services.llm import get_llm
from ..services.settings_store import get_runtime
from ..services.web_search import get_web_provider

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    documents = db.execute(select(func.count(Document.id))).scalar_one() or 0
    active = (
        db.execute(select(func.count(Document.id)).where(Document.status == "active")).scalar_one()
        or 0
    )
    chunks = db.execute(select(func.count(Chunk.id))).scalar_one() or 0
    users = db.execute(select(func.count(User.id))).scalar_one() or 0
    runtime = get_runtime(db)

    llm = get_llm()
    web = get_web_provider()
    embedder = get_embedder()
    return HealthOut(
        status="ok" if chunks > 0 else "degraded",
        app=settings.app_name,
        version=__version__,
        database="sqlite" if settings.resolved_database_url.startswith("sqlite") else "other",
        documents=documents,
        active_documents=active,
        chunks=chunks,
        users=users,
        demo_mode=settings.llm_provider == "demo",
        threshold=runtime.sufficiency_threshold,
        registration_enabled=settings.allow_self_registration,
        registration_requires_invite=bool(settings.registration_invite_code.strip()),
        providers={
            "llm": {"name": llm.name, "available": llm.available, "mode": settings.llm_provider},
            "embeddings": {
                "name": embedder.name,
                "dim": embedder.dim,
                "mode": settings.embedding_provider,
                "warnings": embedder_warnings(),
            },
            "web_search": {
                "name": web.name,
                "available": web.available,
                "mode": settings.web_search_provider,
            },
        },
    )
