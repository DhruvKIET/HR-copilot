from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas import ChatRequest, ChatResponse
from ..services.orchestrator import answer_question
from ..services.security import get_current_user

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Run the full agentic RAG pipeline for one employee question.

    The client may send optional demo context (region/tenure) but role, region
    and document access are always resolved server-side from the demo user id.
    """
    return answer_question(
        db,
        user,
        payload.question,
        region_override=payload.region,
        tenure_override=payload.tenure_months,
    )
