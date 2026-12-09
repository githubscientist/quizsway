import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.quizzes import active_user
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import QuizAttempt, User

router = APIRouter(prefix="/me", tags=["identity"])


class ProgressResponse(BaseModel):
    firstAttempts: int
    correct: int
    accuracyPercent: Optional[float]
    firstAttemptAt: Optional[datetime]
    lastAttemptAt: Optional[datetime]


@router.get("/progress", response_model=ProgressResponse)
def progress(
    response: Response, firebase_user: dict = Depends(require_firebase_user)
) -> ProgressResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        total, correct, first, last = session.execute(
            select(
                func.count(QuizAttempt.id),
                func.coalesce(func.sum(case((QuizAttempt.is_correct.is_(True), 1), else_=0)), 0),
                func.min(QuizAttempt.submitted_at),
                func.max(QuizAttempt.submitted_at),
            ).where(QuizAttempt.user_id == user.id, QuizAttempt.status == "GRADED")
        ).one()
        return ProgressResponse(
            firstAttempts=total,
            correct=correct,
            accuracyPercent=round(correct * 100 / total, 1) if total else None,
            firstAttemptAt=first,
            lastAttemptAt=last,
        )


@router.post("/bootstrap")
def bootstrap(firebase_user: dict = Depends(require_firebase_user)) -> dict:
    firebase_uid = str(firebase_user["uid"])
    base_handle = str(firebase_user.get("name") or firebase_user.get("email") or "learner")
    normalized = "".join(
        character.lower() if character.isalnum() else "-"
        for character in base_handle
    ).strip("-")[:48] or "learner"

    with Session(get_engine(settings.database_url)) as session:
        user = session.scalar(select(User).where(User.firebase_uid == firebase_uid))
        if user is None:
            suffix = uuid.uuid5(uuid.NAMESPACE_URL, firebase_uid).hex[:6]
            user = User(
                firebase_uid=firebase_uid,
                handle_normalized=f"{normalized[:40]}-{suffix}",
                state="ACTIVE",
            )
            session.add(user)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                user = session.scalar(select(User).where(User.firebase_uid == firebase_uid))
                if user is None:
                    raise
            session.refresh(user)

        return {
            "id": str(user.id),
            "handle": user.handle_normalized,
            "termsAccepted": user.terms_version is not None,
        }
