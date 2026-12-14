from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import DEMO_DOCS_DIR
from ..models import Document, User
from .auth import DEMO_PASSWORD, hash_password
from .embeddings import get_embedder
from .ingestion import ingest_document, reindex_document
from .settings_store import ensure_settings, get_runtime

DEMO_NOTICE = "Synthetic demo content — not a real employer policy."

DEMO_USERS: list[dict] = [
    {
        "id": "u-1001",
        "name": "Aarav Sharma",
        "email": "aarav.sharma@example.com",
        "role": "employee",
        "region": "IN",
        "department": "Engineering",
        "tenure_months": 14,
    },
    {
        "id": "u-2001",
        "name": "Maya Iyer",
        "email": "maya.iyer@example.com",
        "role": "admin",
        "region": "IN",
        "department": "Engineering",
        "tenure_months": 60,
    },
    {
        "id": "u-3001",
        "name": "Priya Nair",
        "email": "priya.nair@example.com",
        "role": "hr_admin",
        "region": "IN",
        "department": "People Ops",
        "tenure_months": 84,
    },
    {
        "id": "u-4001",
        "name": "Rohan Mehta",
        "email": "rohan.mehta@example.com",
        "role": "ceo",
        "region": "GLOBAL",
        "department": "Executive Office",
        "tenure_months": 120,
    },
    {
        "id": "u-1002",
        "name": "John Carter",
        "email": "john.carter@example.com",
        "role": "employee",
        "region": "US",
        "department": "Sales",
        "tenure_months": 8,
    },
    {
        "id": "u-1003",
        "name": "Wei Chen",
        "email": "wei.chen@example.com",
        "role": "employee",
        "region": "SG",
        "department": "Finance",
        "tenure_months": 30,
    },
    {
        "id": "u-1004",
        "name": "Lena Fischer",
        "email": "lena.fischer@example.com",
        "role": "employee",
        "region": "UK",
        "department": "Marketing",
        "tenure_months": 18,
    },
]

DEMO_DOCUMENTS: list[dict] = [
    {
        "filename": "india_hr_handbook.md",
        "title": "India HR Handbook",
        "region": "IN",
        "access_role": "employee",
        "version": "3.2",
        "effective_date": date(2025, 7, 1),
        "note": "Core India leave, parental leave, holidays and exit policy.",
    },
    {
        "filename": "global_leave_framework.md",
        "title": "Global Leave Framework",
        "region": "GLOBAL",
        "access_role": "employee",
        "version": "1.4",
        "effective_date": date(2025, 1, 15),
        "note": "Global minimums; regional policies may override upward.",
    },
    {
        "filename": "india_benefits_guide.md",
        "title": "India Benefits Guide",
        "region": "IN",
        "access_role": "employee",
        "version": "2.1",
        "effective_date": date(2025, 4, 1),
        "note": "Health insurance, wellness, PF and gratuity.",
    },
    {
        "filename": "india_expense_policy.md",
        "title": "India Expense and Reimbursement Policy",
        "region": "IN",
        "access_role": "employee",
        "version": "3.0",
        "effective_date": date(2025, 6, 1),
        "note": "Meal, hotel, travel and submission limits.",
    },
    {
        "filename": "india_onboarding_sop.md",
        "title": "India Onboarding and Probation SOP",
        "region": "IN",
        "access_role": "employee",
        "version": "1.8",
        "effective_date": date(2025, 8, 1),
        "note": "Probation, confirmation and onboarding steps.",
    },
    {
        "filename": "global_code_of_conduct.md",
        "title": "Global Code of Conduct",
        "region": "GLOBAL",
        "access_role": "employee",
        "version": "2.3",
        "effective_date": date(2024, 11, 1),
        "note": "Harassment reporting, non-retaliation and conflicts of interest.",
    },
    {
        "filename": "global_it_security_policy.md",
        "title": "Global IT Security and Acceptable Use",
        "region": "GLOBAL",
        "access_role": "employee",
        "version": "1.5",
        "effective_date": date(2025, 5, 1),
        "note": "MFA, BYOD, phishing and data classification.",
    },
    {
        "filename": "manager_people_handbook.md",
        "title": "Manager People Handbook (Restricted)",
        "region": "IN",
        "access_role": "admin",
        "version": "1.2",
        "effective_date": date(2025, 3, 1),
        "note": "Manager-only compensation and people-management guidance.",
    },
    {
        "filename": "us_leave_policy.md",
        "title": "US Leave and Time Off Policy",
        "region": "US",
        "access_role": "employee",
        "version": "2.0",
        "effective_date": date(2025, 2, 1),
        "note": "US PTO, sick, parental and holiday entitlements.",
    },
    {
        "filename": "india_legacy_leave_circular_2021.md",
        "title": "Legacy India Leave Circular (2021)",
        "region": "IN",
        "access_role": "employee",
        "version": "1.0",
        "effective_date": date(2021, 4, 1),
        "note": "Intentionally retained to demonstrate conflict detection (casual leave 10 vs 8 days).",
    },
]


def seed_demo_data(db: Session) -> dict[str, int]:
    """Idempotent: creates demo users/documents only when missing, and reindexes
    documents whose stored embeddings were produced by a different model."""
    ensure_settings(db)
    created_users = 0
    created_documents = 0
    reindexed = 0

    for spec in DEMO_USERS:
        existing_user = db.get(User, spec["id"])
        if existing_user is None:
            db.add(
                User(
                    **spec,
                    password_hash=hash_password(DEMO_PASSWORD),
                    is_active=True,
                )
            )
            created_users += 1
            continue
        changed = False
        if not existing_user.email:
            existing_user.email = spec.get("email")
            changed = True
        if not existing_user.password_hash:
            existing_user.password_hash = hash_password(DEMO_PASSWORD)
            changed = True
        if existing_user.role == "manager":
            existing_user.role = "admin"
            changed = True
        if changed:
            db.add(existing_user)
    db.commit()

    existing = db.execute(select(func.count(Document.id))).scalar_one() or 0
    runtime = get_runtime(db)
    embedder_name = get_embedder().name

    if existing == 0:
        for spec in DEMO_DOCUMENTS:
            path = DEMO_DOCS_DIR / spec["filename"]
            if not path.exists():  # pragma: no cover - packaging guard
                continue
            ingest_document(
                db,
                path=path,
                filename=spec["filename"],
                title=spec["title"],
                region=spec["region"],
                access_role=spec["access_role"],
                version=spec["version"],
                effective_date=spec["effective_date"],
                is_synthetic=True,
                source_note=f"{DEMO_NOTICE} {spec['note']}",
                pii_redaction=runtime.pii_redaction_enabled,
            )
            created_documents += 1
    else:
        for document in db.execute(select(Document)).scalars():
            if document.embedding_model != embedder_name:
                try:
                    reindex_document(db, document, pii_redaction=runtime.pii_redaction_enabled)
                    reindexed += 1
                except Exception:  # noqa: BLE001 - keep serving other docs
                    db.rollback()

    return {
        "users_created": created_users,
        "documents_created": created_documents,
        "documents_reindexed": reindexed,
    }
