from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..db import get_db
from ..models import Document, User
from ..schemas import DocumentOut, DocumentUpdate
from ..services.hybrid_search import allowed_roles
from ..services.ingestion import (
    IngestionError,
    delete_document,
    ingest_document,
    reindex_document,
    save_upload,
)
from ..services.security import require_permission
from ..services.settings_store import get_runtime

router = APIRouter(tags=["documents"])

VALID_REGIONS = {
    "IN", "US", "SG", "UK", "DE", "FR", "NL", "CA", "AU",
    "JP", "AE", "BR", "ZA", "PH", "GLOBAL",
}
VALID_ROLES = {"employee", "admin", "hr_admin", "ceo"}


def _visible_documents(db: Session, user: User) -> list[Document]:
    if user.role == "hr_admin":
        query = (
            select(Document)
            .where(Document.region.in_(VALID_REGIONS))
            .order_by(Document.created_at.desc())
        )
        return list(db.execute(query).scalars())
    roles = allowed_roles(user.role)
    query = (
        select(Document)
        .where(
            Document.status == "active",
            Document.access_role.in_(roles),
            Document.region.in_([user.region, "GLOBAL"]),
        )
        .order_by(Document.created_at.desc())
    )
    return list(db.execute(query).scalars())


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    user: User = Depends(require_permission("documents.view_authorized")),
    db: Session = Depends(get_db),
) -> list[DocumentOut]:
    """Employees see only documents they can actually retrieve from.

    HR admins additionally see inactive documents so they can re-activate them.
    """
    return [DocumentOut.model_validate(doc) for doc in _visible_documents(db, user)]


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: str,
    user: User = Depends(require_permission("documents.view_authorized")),
    db: Session = Depends(get_db),
) -> DocumentOut:
    document = db.get(Document, document_id)
    if document is None or document not in _visible_documents(db, user):
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentOut.model_validate(document)


@router.post("/documents/upload", response_model=DocumentOut)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(...),
    region: str = Form("GLOBAL"),
    access_role: str = Form("employee"),
    version: str = Form("1.0"),
    effective_date: str | None = Form(None),
    user: User = Depends(require_permission("documents.manage")),
    db: Session = Depends(get_db),
) -> DocumentOut:
    if region not in VALID_REGIONS:
        raise HTTPException(status_code=400, detail=f"region must be one of {sorted(VALID_REGIONS)}")
    if access_role not in VALID_ROLES:
        raise HTTPException(
            status_code=400, detail=f"access_role must be one of {sorted(VALID_ROLES)}"
        )
    parsed_date: date | None = None
    if effective_date:
        try:
            parsed_date = date.fromisoformat(effective_date)
        except ValueError:
            raise HTTPException(status_code=400, detail="effective_date must be ISO format (YYYY-MM-DD).")

    filename = file.filename or "upload.md"
    payload = await file.read()
    if len(payload) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413, detail=f"File is larger than the {settings.max_upload_mb:g} MB limit."
        )

    runtime = get_runtime(db)
    try:
        path = save_upload(payload, filename, settings.max_upload_mb)
        document = ingest_document(
            db,
            path=path,
            filename=filename,
            title=title,
            region=region,
            access_role=access_role,
            version=version,
            effective_date=parsed_date,
            is_synthetic=False,
            source_note="Uploaded via HR admin console.",
            pii_redaction=runtime.pii_redaction_enabled,
        )
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return DocumentOut.model_validate(document)


@router.post("/documents/{document_id}/reindex", response_model=DocumentOut)
def reindex(
    document_id: str,
    user: User = Depends(require_permission("documents.manage")),
    db: Session = Depends(get_db),
) -> DocumentOut:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    if document.region not in VALID_REGIONS:
        raise HTTPException(status_code=403, detail="Document is outside the configured regional scope.")
    runtime = get_runtime(db)
    try:
        reindex_document(db, document, pii_redaction=runtime.pii_redaction_enabled)
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return DocumentOut.model_validate(document)


@router.patch("/documents/{document_id}", response_model=DocumentOut)
def update_document(
    document_id: str,
    payload: DocumentUpdate,
    user: User = Depends(require_permission("documents.manage")),
    db: Session = Depends(get_db),
) -> DocumentOut:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    if document.region not in VALID_REGIONS:
        raise HTTPException(status_code=403, detail="Document is outside the configured regional scope.")

    if payload.title is not None:
        document.title = payload.title
    if payload.status is not None:
        document.status = payload.status
    if payload.version is not None:
        document.version = payload.version
    if "effective_date" in payload.model_fields_set:
        document.effective_date = payload.effective_date
    if payload.region is not None:
        if payload.region not in VALID_REGIONS:
            raise HTTPException(
                status_code=400,
                detail=f"region must be one of {sorted(VALID_REGIONS)}",
            )
        document.region = payload.region
    if payload.access_role is not None:
        document.access_role = payload.access_role

    db.commit()
    db.refresh(document)
    return DocumentOut.model_validate(document)


@router.delete("/documents/{document_id}")
def remove_document(
    document_id: str,
    user: User = Depends(require_permission("documents.manage")),
    db: Session = Depends(get_db),
) -> dict:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    if document.region not in VALID_REGIONS:
        raise HTTPException(status_code=403, detail="Document is outside the configured regional scope.")
    delete_document(db, document)
    return {"ok": True, "id": document_id}
