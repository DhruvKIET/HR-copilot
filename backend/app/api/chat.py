from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import HiddenChatHistory, Trace, User
from ..schemas import ChatRequest, ChatResponse, TraceOut
from ..services.conversations import append_message, create_conversation, get_conversation
from ..services.orchestrator import answer_question
from ..services.security import require_permission

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    user: User = Depends(require_permission("chat.ask")),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Run the full agentic RAG pipeline and persist an owner-scoped thread.

    Role, region and document access are resolved server-side from the session,
    never from the request body.
    """
    if payload.conversation_id:
        conversation = get_conversation(db, user, payload.conversation_id)
    else:
        conversation = create_conversation(db, user)

    append_message(
        db,
        conversation,
        role="user",
        content=payload.question,
        status_value="complete",
        source=None,
        meta={"channel": "chat"},
    )

    response = answer_question(
        db,
        user,
        payload.question,
        conversation_id=conversation.id,
    )

    assistant = append_message(
        db,
        conversation,
        role="assistant",
        content=response.answer,
        status_value=response.status,
        source=response.source,
        citations=[citation.model_dump() for citation in response.citations],
        web_citations=[citation.model_dump() for citation in response.web_citations],
        trace_id=response.trace_id,
        meta={
            "decision": response.decision.action,
            "topic_classification": response.topic_classification,
            "guardrail_action": response.guardrail_action,
            "security_flags": response.security_flags,
            "clarification": response.clarification,
            "escalation_id": response.escalation.id if response.escalation else None,
        },
    )

    response.conversation_id = conversation.id
    response.message_id = assistant.id

    # Link the immutable trace to the assistant message for later audit.
    trace = db.get(Trace, response.trace_id)
    if trace is not None:
        trace.message_id = assistant.id
        db.commit()

    return response


@router.get("/chat/history", response_model=list[TraceOut])
def chat_history(
    user: User = Depends(require_permission("chat.own_history")),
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
    user: User = Depends(require_permission("chat.own_history")),
    db: Session = Depends(get_db),
) -> None:
    trace = db.get(Trace, trace_id)
    if trace is None or trace.user_id != user.id:
        raise HTTPException(status_code=404, detail="Chat history item not found.")
    if db.get(HiddenChatHistory, (user.id, trace_id)) is None:
        db.add(HiddenChatHistory(user_id=user.id, trace_id=trace_id))
        db.commit()
