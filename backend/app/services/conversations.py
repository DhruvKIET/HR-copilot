"""Owner-scoped conversation persistence.

Every query is scoped to the authenticated user. A conversation that belongs to
another user is reported as ``404`` so its existence is not disclosed.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import Conversation, Message, User, utcnow


def _title_from(question: str, fallback: str = "New chat") -> str:
    clean = " ".join((question or "").split())
    if not clean:
        return fallback
    return clean[:80]


def create_conversation(db: Session, user: User, title: str | None = None) -> Conversation:
    conversation = Conversation(
        id=str(uuid.uuid4()),
        owner_user_id=user.id,
        title=(title or "New chat")[:160],
        status="active",
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def list_conversations(db: Session, user: User, include_archived: bool = False) -> list[Conversation]:
    stmt = (
        select(Conversation)
        .where(Conversation.owner_user_id == user.id)
        .options(selectinload(Conversation.messages))
        .order_by(Conversation.updated_at.desc())
    )
    if not include_archived:
        stmt = stmt.where(Conversation.status == "active")
    return list(db.execute(stmt).scalars().unique())


def get_conversation(db: Session, user: User, conversation_id: str) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.owner_user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return conversation


def append_message(
    db: Session,
    conversation: Conversation,
    *,
    role: str,
    content: str,
    status_value: str = "complete",
    source: str | None = None,
    citations: list[dict[str, Any]] | None = None,
    web_citations: list[dict[str, Any]] | None = None,
    trace_id: str | None = None,
    meta: dict[str, Any] | None = None,
    commit: bool = True,
) -> Message:
    message = Message(
        id=str(uuid.uuid4()),
        conversation_id=conversation.id,
        role=role,
        content=content,
        status=status_value,
        source=source,
        citations=citations or [],
        web_citations=web_citations or [],
        trace_id=trace_id,
        meta=meta or {},
    )
    db.add(message)
    conversation.updated_at = utcnow()
    if conversation.title in {"", "New chat"} and role == "user":
        conversation.title = _title_from(content)
    if commit:
        db.commit()
        db.refresh(message)
    return message


def update_conversation(
    db: Session,
    conversation: Conversation,
    *,
    title: str | None = None,
    status_value: str | None = None,
) -> Conversation:
    if title is not None:
        conversation.title = title[:160]
    if status_value is not None:
        conversation.status = status_value
        conversation.archived_at = utcnow() if status_value == "archived" else None
    conversation.updated_at = utcnow()
    db.commit()
    db.refresh(conversation)
    return conversation


def delete_conversation(db: Session, conversation: Conversation) -> None:
    db.delete(conversation)
    db.commit()


def message_to_dict(message: Message) -> dict[str, Any]:
    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "role": message.role,
        "content": message.content,
        "status": message.status,
        "source": message.source,
        "citations": message.citations or [],
        "web_citations": message.web_citations or [],
        "trace_id": message.trace_id,
        "meta": message.meta or {},
        "created_at": message.created_at,
    }


def summary_to_dict(conversation: Conversation, include_messages: bool = False) -> dict[str, Any]:
    messages = sorted(conversation.messages, key=lambda item: item.created_at)
    data: dict[str, Any] = {
        "id": conversation.id,
        "title": conversation.title,
        "status": conversation.status,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "message_count": len(messages),
        "last_message_preview": (
            (messages[-1].content or "")[:120] if messages else None
        ),
    }
    if include_messages:
        data["messages"] = [message_to_dict(message) for message in messages]
    return data
