from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import HiddenChatHistory, Trace, User
from ..schemas import ChatRequest, ChatResponse, TraceOut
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

    Role, region and document access are resolved server-side from the user id.
    """
    return answer_question(
        db,
        user,
        payload.question,
    )


@router.get("/chat/history", response_model=list[TraceOut])
def chat_history(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TraceOut]:
    hidden = and_(
        HiddenChatHistory.user_id == user.id,
        HiddenChatHistory.trace_id == Trace.id,
    )
    traces = db.execute(
        select(Trace)
        .outerjoin(HiddenChatHistory, hidden)
        .where(Trace.user_id == user.id, HiddenChatHistory.trace_id.is_(None))
        .order_by(Trace.created_at.asc())
    ).scalars()
    return [TraceOut.model_validate(trace) for trace in traces]


@router.delete("/chat/history/{trace_id}", status_code=204)
def hide_chat_history(
    trace_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    trace = db.get(Trace, trace_id)
    if trace is None or trace.user_id != user.id:
        raise HTTPException(status_code=404, detail="Chat history item not found.")
    if db.get(HiddenChatHistory, (user.id, trace_id)) is None:
        db.add(HiddenChatHistory(user_id=user.id, trace_id=trace_id))
        db.commit()
