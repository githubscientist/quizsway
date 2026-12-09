from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.quizzes import active_user, published_question
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import QuizLike
from app.safety import ensure_users_not_blocked

router = APIRouter(prefix="/quizzes", tags=["social"])


class LikeResponse(BaseModel):
    liked: bool
    likeCount: int


def like_response(session: Session, user_id: UUID, quiz_id: UUID) -> LikeResponse:
    liked = session.get(QuizLike, (user_id, quiz_id)) is not None
    count = session.scalar(
        select(func.count()).select_from(QuizLike).where(QuizLike.quiz_id == quiz_id)
    )
    return LikeResponse(liked=liked, likeCount=count or 0)


@router.put("/{quiz_id}/like", response_model=LikeResponse)
def like_quiz(
    quiz_id: UUID, response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> LikeResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        quiz, _ = published_question(session, quiz_id)
        ensure_users_not_blocked(session, user.id, quiz.author_id)
        if session.get(QuizLike, (user.id, quiz_id)) is None:
            session.add(QuizLike(user_id=user.id, quiz_id=quiz_id))
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if session.get(QuizLike, (user.id, quiz_id)) is None:
                    raise
        return like_response(session, user.id, quiz_id)


@router.delete("/{quiz_id}/like", response_model=LikeResponse)
def unlike_quiz(
    quiz_id: UUID, response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> LikeResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        published_question(session, quiz_id)
        like = session.get(QuizLike, (user.id, quiz_id))
        if like is not None:
            session.delete(like)
            session.commit()
        return like_response(session, user.id, quiz_id)
