from typing import Optional, Union
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

from app.models import UserBlock

UserIdExpression = Union[
    UUID,
    InstrumentedAttribute[UUID],
    InstrumentedAttribute[Optional[UUID]],
]


def block_relationship(
    first_user_id: UUID, second_user_id: UserIdExpression
) -> ColumnElement[bool]:
    return exists(select(UserBlock.blocker_id).where(
        or_(
            (UserBlock.blocker_id == first_user_id)
            & (UserBlock.blocked_user_id == second_user_id),
            (UserBlock.blocker_id == second_user_id)
            & (UserBlock.blocked_user_id == first_user_id),
        )
    ))


def ensure_users_not_blocked(
    session: Session, first_user_id: UUID, second_user_id: Optional[UUID]
) -> None:
    if second_user_id is not None and session.scalar(
        select(block_relationship(first_user_id, second_user_id))
    ):
        raise HTTPException(status_code=403, detail="interaction unavailable")
