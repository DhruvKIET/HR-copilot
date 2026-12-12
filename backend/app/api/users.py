from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..schemas import UserOut
from ..services.security import get_demo_users

router = APIRouter(tags=["users"])


@router.get("/users", response_model=list[UserOut])
def list_demo_users(db: Session = Depends(get_db)) -> list[UserOut]:
    """Demo identity picker. No passwords: this is explicitly a local demo."""
    return [UserOut.model_validate(user) for user in get_demo_users(db)]
