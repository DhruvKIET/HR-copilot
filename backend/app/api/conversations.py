from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..schemas import (
    ConversationCreate,
    ConversationDetail,
    ConversationListOut,
    ConversationSummary,
    ConversationUpdate,
)
from ..services.conversations import (
    create_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    summary_to_dict,
    update_conversation,
)
from ..services.security import require_permission

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=ConversationListOut)
def list_my_conversations(
    include_archived: bool = Query(default=False),
    user: User = Depends(require_permission("conversations.own")),
    db: Session = Depends(get_db),
) -> ConversationListOut:
    rows = list_conversations(db, user, include_archived=include_archived)
    return ConversationListOut(
        conversations=[ConversationSummary(**summary_to_dict(row)) for row in rows]
    )


@router.post("", response_model=ConversationSummary, status_code=status.HTTP_201_CREATED)
def create_my_conversation(
    payload: ConversationCreate,
    user: User = Depends(require_permission("conversations.own")),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    conversation = create_conversation(db, user, payload.title)
    return ConversationSummary(**summary_to_dict(conversation))


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_my_conversation(
    conversation_id: str,
    user: User = Depends(require_permission("conversations.own")),
    db: Session = Depends(get_db),
) -> ConversationDetail:
    conversation = get_conversation(db, user, conversation_id)
    return ConversationDetail(**summary_to_dict(conversation, include_messages=True))


@router.patch("/{conversation_id}", response_model=ConversationSummary)
def update_my_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    user: User = Depends(require_permission("conversations.own")),
    db: Session = Depends(get_db),
) -> ConversationSummary:
    conversation = get_conversation(db, user, conversation_id)
    updated = update_conversation(
        db,
        conversation,
        title=payload.title,
        status_value=payload.status,
    )
    return ConversationSummary(**summary_to_dict(updated))


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_conversation(
    conversation_id: str,
    user: User = Depends(require_permission("conversations.own")),
    db: Session = Depends(get_db),
) -> None:
    conversation = get_conversation(db, user, conversation_id)
    delete_conversation(db, conversation)
