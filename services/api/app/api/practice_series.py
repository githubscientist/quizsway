from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.comments import moderator_user
from app.api.exams import visible_cycle
from app.api.feed import optional_firebase_user
from app.api.quizzes import QuizResponse, active_user, quiz_response
from app.api.syllabuses import current_syllabus, leaf_ids
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import (
    ExamPracticeSeries,
    ExamPracticeSeriesItem,
    QuestionAnswerKey,
    QuestionExamMap,
    QuestionVersion,
    Quiz,
)
from app.safety import block_relationship

router = APIRouter(tags=["exam practice series"])


class PublishSeriesRequest(BaseModel):
    requestId: UUID
    cycleId: UUID
    title: str = Field(min_length=1, max_length=200)
    quizIds: list[UUID] = Field(min_length=2, max_length=100)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value

    @field_validator("quizIds")
    @classmethod
    def distinct_quizzes(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("quiz IDs must be unique")
        return value


class SeriesSummary(BaseModel):
    id: UUID
    cycleId: UUID
    title: str
    questionCount: int


class SeriesPage(BaseModel):
    items: list[SeriesSummary]
    nextCursor: Optional[UUID]


class SeriesDetail(SeriesSummary):
    quizzes: list[QuizResponse]


def available_items(session: Session, series_id: UUID) -> list[tuple[Quiz, QuestionVersion]]:
    items = session.execute(
        select(ExamPracticeSeriesItem, Quiz, QuestionVersion)
        .join(Quiz, Quiz.id == ExamPracticeSeriesItem.quiz_id)
        .join(QuestionVersion, QuestionVersion.id == ExamPracticeSeriesItem.question_version_id)
        .where(ExamPracticeSeriesItem.series_id == series_id)
        .order_by(ExamPracticeSeriesItem.position)
    ).all()
    if not items or any(
        quiz.lifecycle != "PUBLISHED" or quiz.visibility != "PUBLIC"
        or quiz.question_version_id != question.id or question.status != "APPROVED"
        for _, quiz, question in items
    ):
        raise HTTPException(status_code=404, detail="practice series unavailable")
    return [(quiz, question) for _, quiz, question in items]


def replay_series(
    session: Session, request: PublishSeriesRequest, moderator_id: UUID
) -> Optional[SeriesDetail]:
    series = session.get(ExamPracticeSeries, request.requestId)
    if series is None:
        return None
    ids = list(session.scalars(
        select(ExamPracticeSeriesItem.quiz_id)
        .where(ExamPracticeSeriesItem.series_id == series.id)
        .order_by(ExamPracticeSeriesItem.position)
    ))
    if (
        series.published_by != moderator_id or series.cycle_id != request.cycleId
        or series.title != request.title or ids != request.quizIds
    ):
        raise HTTPException(status_code=409, detail="request ID already used")
    visible_cycle(session, series.cycle_id)
    items = available_items(session, series.id)
    return SeriesDetail(
        id=series.id, cycleId=series.cycle_id, title=series.title,
        questionCount=len(items),
        quizzes=[quiz_response(quiz, question) for quiz, question in items],
    )


@router.post(
    "/admin/practice-series", response_model=SeriesDetail, status_code=201,
    responses={200: {"model": SeriesDetail, "description": "Idempotent replay"}},
)
def publish_series(
    request: PublishSeriesRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> SeriesDetail:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        moderator = moderator_user(session, firebase_user)
        moderator_id = moderator.id
        existing = replay_series(session, request, moderator_id)
        if existing is not None:
            response.status_code = 200
            return existing
        _, nodes = current_syllabus(session, request.cycleId)
        mapped = exists(select(QuestionExamMap.id).where(
            QuestionExamMap.question_version_id == QuestionVersion.id,
            QuestionExamMap.node_id.in_(leaf_ids(nodes)),
            QuestionExamMap.review_state == "APPROVED",
        ))
        rows = session.execute(
            select(Quiz, QuestionVersion)
            .join(QuestionVersion, QuestionVersion.id == Quiz.question_version_id)
            .join(QuestionAnswerKey, QuestionAnswerKey.question_version_id == QuestionVersion.id)
            .where(
                Quiz.id.in_(request.quizIds),
                Quiz.lifecycle == "PUBLISHED",
                Quiz.visibility == "PUBLIC",
                QuestionVersion.status == "APPROVED",
                QuestionVersion.reviewed_by.is_not(None),
                QuestionVersion.approved_at.is_not(None),
                mapped,
            )
        ).all()
        by_id = {quiz.id: (quiz, question) for quiz, question in rows}
        if len(by_id) != len(request.quizIds):
            raise HTTPException(status_code=422, detail="all quizzes must be reviewed and mapped")
        if len({question.question_id for _, question in rows}) != len(rows):
            raise HTTPException(status_code=422, detail="series contains duplicate questions")
        series = ExamPracticeSeries(
            id=request.requestId, cycle_id=request.cycleId, title=request.title,
            published_by=moderator_id,
            published_at=datetime.now(timezone.utc),
        )
        try:
            session.add(series)
            session.flush()
            for position, quiz_id in enumerate(request.quizIds):
                session.add(ExamPracticeSeriesItem(
                    series_id=series.id, position=position, quiz_id=quiz_id,
                    question_version_id=by_id[quiz_id][1].id,
                ))
            session.commit()
        except IntegrityError:
            session.rollback()
            existing = replay_series(session, request, moderator_id)
            if existing is None:
                raise
            response.status_code = 200
            return existing
        return SeriesDetail(
            id=series.id, cycleId=series.cycle_id, title=series.title,
            questionCount=len(request.quizIds),
            quizzes=[quiz_response(*by_id[quiz_id]) for quiz_id in request.quizIds],
        )


@router.get("/exam-cycles/{cycle_id}/practice-series", response_model=SeriesPage)
def list_series(
    cycle_id: UUID,
    limit: int = Query(default=20, ge=1, le=50),
    cursor: Optional[UUID] = None,
) -> SeriesPage:
    with Session(get_engine(settings.database_url)) as session:
        visible_cycle(session, cycle_id)
        unavailable = exists(
            select(ExamPracticeSeriesItem.series_id)
            .join(Quiz, Quiz.id == ExamPracticeSeriesItem.quiz_id)
            .join(QuestionVersion, QuestionVersion.id == ExamPracticeSeriesItem.question_version_id)
            .where(
                ExamPracticeSeriesItem.series_id == ExamPracticeSeries.id,
                or_(
                    Quiz.lifecycle != "PUBLISHED", Quiz.visibility != "PUBLIC",
                    Quiz.question_version_id.is_(None),
                    Quiz.question_version_id != ExamPracticeSeriesItem.question_version_id,
                    QuestionVersion.status != "APPROVED",
                ),
            )
        )
        query = select(ExamPracticeSeries).where(
            ExamPracticeSeries.cycle_id == cycle_id, ~unavailable
        )
        if cursor:
            query = query.where(ExamPracticeSeries.id > cursor)
        series_rows = session.scalars(query.order_by(ExamPracticeSeries.id).limit(limit + 1)).all()
        page = series_rows[:limit]
        counts = dict(session.execute(
            select(ExamPracticeSeriesItem.series_id, func.count())
            .where(ExamPracticeSeriesItem.series_id.in_([series.id for series in page]))
            .group_by(ExamPracticeSeriesItem.series_id)
        ).all())
        return SeriesPage(
            items=[SeriesSummary(
                id=series.id, cycleId=series.cycle_id, title=series.title,
                questionCount=counts.get(series.id, 0),
            ) for series in page],
            nextCursor=page[-1].id if len(series_rows) > limit else None,
        )


@router.get("/practice-series/{series_id}", response_model=SeriesDetail)
def get_series(
    series_id: UUID,
    response: Response,
    firebase_user: Optional[dict] = Depends(optional_firebase_user),
) -> SeriesDetail:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user) if firebase_user is not None else None
        series = session.get(ExamPracticeSeries, series_id)
        if series is None:
            raise HTTPException(status_code=404, detail="practice series unavailable")
        visible_cycle(session, series.cycle_id)
        items = available_items(session, series.id)
        if user is not None and session.scalar(select(exists().where(
            Quiz.id.in_([quiz.id for quiz, _ in items]),
            block_relationship(user.id, Quiz.author_id),
        ))):
            raise HTTPException(status_code=404, detail="practice series unavailable")
        return SeriesDetail(
            id=series.id, cycleId=series.cycle_id, title=series.title,
            questionCount=len(items), quizzes=[quiz_response(quiz, question)
                                             for quiz, question in items],
        )
