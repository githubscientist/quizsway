from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.quizzes import (
    QuizResponse,
    active_user,
    public_question_condition,
    published_question,
    quiz_response,
)
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import QuestionVersion, Quiz, QuizBookmark
from app.safety import block_relationship, ensure_users_not_blocked

router = APIRouter(tags=["bookmarks"])


class BookmarkResponse(BaseModel):
    bookmarked: bool


class SavedQuiz(BaseModel):
    quiz: QuizResponse
    bookmarkId: int


class BookmarksResponse(BaseModel):
    items: list[SavedQuiz]
    nextCursor: Optional[str]


def bookmark_for_user(session: Session, user_id: UUID, quiz_id: UUID) -> Optional[QuizBookmark]:
    return session.scalar(select(QuizBookmark).where(
        QuizBookmark.user_id == user_id,
        QuizBookmark.quiz_id == quiz_id,
    ))


@router.put("/quizzes/{quiz_id}/bookmark", response_model=BookmarkResponse)
def bookmark_quiz(
    quiz_id: UUID,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> BookmarkResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        quiz, _ = published_question(session, quiz_id)
        ensure_users_not_blocked(session, user.id, quiz.author_id)
        if bookmark_for_user(session, user.id, quiz_id) is None:
            session.add(QuizBookmark(user_id=user.id, quiz_id=quiz_id))
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if bookmark_for_user(session, user.id, quiz_id) is None:
                    raise
        return BookmarkResponse(bookmarked=True)


@router.delete("/quizzes/{quiz_id}/bookmark", response_model=BookmarkResponse)
def remove_bookmark(
    quiz_id: UUID,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> BookmarkResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        session.execute(delete(QuizBookmark).where(
            QuizBookmark.user_id == user.id,
            QuizBookmark.quiz_id == quiz_id,
        ))
        session.commit()
        return BookmarkResponse(bookmarked=False)


@router.get("/me/bookmarks", response_model=BookmarksResponse)
def list_bookmarks(
    response: Response,
    limit: int = Query(default=20, ge=1, le=50),
    cursor: Optional[str] = None,
    firebase_user: dict = Depends(require_firebase_user),
) -> BookmarksResponse:
    response.headers["Cache-Control"] = "private, no-store"
    cursor_id = None
    if cursor is not None:
        try:
            cursor_id = int(cursor)
            if cursor_id < 1:
                raise ValueError("invalid cursor")
        except ValueError as error:
            raise HTTPException(status_code=400, detail="invalid cursor") from error

    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        query = (
            select(QuizBookmark, Quiz, QuestionVersion)
            .join(Quiz, Quiz.id == QuizBookmark.quiz_id)
            .join(QuestionVersion, Quiz.question_version_id == QuestionVersion.id)
            .where(QuizBookmark.user_id == user.id, public_question_condition())
            .where(~block_relationship(user.id, Quiz.author_id))
        )
        if cursor_id is not None:
            query = query.where(QuizBookmark.id < cursor_id)
        rows = session.execute(
            query.order_by(QuizBookmark.id.desc()).limit(limit + 1)
        ).all()
        page = rows[:limit]
        items = [
            SavedQuiz(quiz=quiz_response(quiz, question), bookmarkId=bookmark.id)
            for bookmark, quiz, question in page
        ]
        next_cursor = str(page[-1][0].id) if len(rows) > limit else None
        return BookmarksResponse(items=items, nextCursor=next_cursor)
