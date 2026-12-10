from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.engine import Row
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.comments import moderator_user
from app.api.exams import ensure_utc, visible_cycle
from app.api.quizzes import active_user
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import TimedMock, TimedMockAttempt
from app.safety import ensure_users_not_blocked


def mocks_enabled() -> None:
    if not settings.timed_mocks_enabled:
        raise HTTPException(status_code=404, detail="timed mocks are unavailable")


router = APIRouter(tags=["timed mocks"], dependencies=[Depends(mocks_enabled)])


class MockOption(BaseModel):
    id: str = Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_-]*$")
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def clean_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("option text cannot be blank")
        return value


class MockQuestion(BaseModel):
    stem: str = Field(min_length=10, max_length=2000)
    options: list[MockOption] = Field(min_length=2, max_length=6)
    correctOptionId: str
    explanation: str = Field(min_length=1, max_length=3000)

    @field_validator("stem")
    @classmethod
    def clean_stem(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 10:
            raise ValueError("question text must contain at least 10 characters")
        return value

    @field_validator("explanation")
    @classmethod
    def clean_explanation(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("explanation cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_options(self) -> "MockQuestion":
        ids = [option.id for option in self.options]
        if len(set(ids)) != len(ids) or self.correctOptionId not in ids:
            raise ValueError("options must have distinct IDs and include the correct option")
        return self


class PublishMockRequest(BaseModel):
    requestId: UUID
    cycleId: UUID
    title: str = Field(min_length=1, max_length=200)
    durationSeconds: int = Field(ge=60, le=14400)
    correctPoints: int = Field(ge=1, le=100000, description="Points in hundredths.")
    incorrectPenalty: int = Field(
        ge=0, le=100000, description="Points deducted in hundredths."
    )
    rightsAttested: Literal[True]
    questions: list[MockQuestion] = Field(min_length=2, max_length=100)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title cannot be blank")
        return value


class MockSummary(BaseModel):
    id: UUID
    cycleId: UUID
    title: str
    durationSeconds: int
    correctPoints: int = Field(description="Points in hundredths.")
    incorrectPenalty: int = Field(description="Points deducted in hundredths.")
    questionCount: int


class MockPage(BaseModel):
    items: list[MockSummary]
    nextCursor: Optional[UUID]


class AnswerUpdate(BaseModel):
    revision: int = Field(ge=0)
    optionId: Optional[str] = Field(max_length=32)
    flagged: bool


class MockQuestionView(BaseModel):
    index: int
    stem: str
    options: list[MockOption]
    selectedOptionId: Optional[str] = None
    flagged: bool
    correctOptionId: Optional[str] = None
    explanation: Optional[str] = None
    correct: Optional[bool] = None


class MockAttemptView(BaseModel):
    mock: MockSummary
    status: Literal["IN_PROGRESS", "SUBMITTED"]
    startedAt: datetime
    deadlineAt: datetime
    serverTime: datetime
    submittedAt: Optional[datetime] = None
    revision: int
    score: Optional[int] = Field(default=None, description="Score in hundredths.")
    maximumScore: Optional[int] = Field(default=None, description="Maximum score in hundredths.")
    questions: list[MockQuestionView]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def summary(mock: TimedMock) -> MockSummary:
    return MockSummary(
        id=mock.id, cycleId=mock.cycle_id, title=mock.title,
        durationSeconds=mock.duration_seconds, correctPoints=mock.correct_points,
        incorrectPenalty=mock.incorrect_penalty, questionCount=len(mock.questions),
    )


def summary_query(session: Session):
    question_count = (
        func.jsonb_array_length(TimedMock.questions)
        if session.get_bind().dialect.name == "postgresql"
        else func.json_array_length(TimedMock.questions)
    )
    return select(
        TimedMock.id, TimedMock.cycle_id, TimedMock.title, TimedMock.duration_seconds,
        TimedMock.correct_points, TimedMock.incorrect_penalty,
        question_count.label("question_count"),
    )


def summary_row(row: Row) -> MockSummary:
    return MockSummary(
        id=row.id, cycleId=row.cycle_id, title=row.title, durationSeconds=row.duration_seconds,
        correctPoints=row.correct_points, incorrectPenalty=row.incorrect_penalty,
        questionCount=row.question_count,
    )


def replay_mock(
    session: Session, request: PublishMockRequest, moderator_id: UUID
) -> Optional[MockSummary]:
    mock = session.get(TimedMock, request.requestId)
    if mock is None:
        return None
    if (
        mock.published_by != moderator_id or mock.cycle_id != request.cycleId
        or mock.title != request.title or mock.duration_seconds != request.durationSeconds
        or mock.correct_points != request.correctPoints
        or mock.incorrect_penalty != request.incorrectPenalty
        or mock.questions != [question.model_dump() for question in request.questions]
    ):
        raise HTTPException(status_code=409, detail="request ID already used")
    visible_cycle(session, mock.cycle_id)
    return summary(mock)


@router.post(
    "/admin/timed-mocks", response_model=MockSummary, status_code=201,
    responses={200: {"model": MockSummary, "description": "Idempotent replay"}},
)
def publish_mock(
    request: PublishMockRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> MockSummary:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        moderator_id = moderator_user(session, firebase_user).id
        existing = replay_mock(session, request, moderator_id)
        if existing is not None:
            response.status_code = 200
            return existing
        visible_cycle(session, request.cycleId)
        mock = TimedMock(
            id=request.requestId, cycle_id=request.cycleId, title=request.title,
            duration_seconds=request.durationSeconds, correct_points=request.correctPoints,
            incorrect_penalty=request.incorrectPenalty,
            questions=[question.model_dump() for question in request.questions],
            published_by=moderator_id, published_at=now_utc(),
        )
        try:
            session.add(mock)
            session.commit()
        except IntegrityError:
            session.rollback()
            existing = replay_mock(session, request, moderator_id)
            if existing is None:
                raise
            response.status_code = 200
            return existing
        return summary(mock)


@router.get("/exam-cycles/{cycle_id}/timed-mocks", response_model=MockPage)
def list_mocks(
    cycle_id: UUID, response: Response,
    limit: int = Query(default=20, ge=1, le=50), cursor: Optional[UUID] = None,
) -> MockPage:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        visible_cycle(session, cycle_id)
        query = summary_query(session).where(TimedMock.cycle_id == cycle_id)
        if cursor:
            query = query.where(TimedMock.id > cursor)
        rows = session.execute(query.order_by(TimedMock.id).limit(limit + 1)).all()
        page = rows[:limit]
        return MockPage(
            items=[summary_row(row) for row in page],
            nextCursor=page[-1].id if len(rows) > limit else None,
        )


@router.get("/timed-mocks/{mock_id}", response_model=MockSummary)
def mock_details(mock_id: UUID, response: Response) -> MockSummary:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        row = session.execute(summary_query(session).where(TimedMock.id == mock_id)).first()
        if row is None:
            raise HTTPException(status_code=404, detail="timed mock not found")
        visible_cycle(session, row.cycle_id)
        return summary_row(row)


def lock_transaction(session: Session) -> None:
    if session.get_bind().dialect.name == "sqlite":
        session.execute(text("BEGIN IMMEDIATE"))


def get_mock(session: Session, mock_id: UUID, *, lock: bool = False) -> TimedMock:
    query = select(TimedMock).where(TimedMock.id == mock_id)
    if lock:
        query = query.with_for_update()
    mock = session.scalar(query)
    if mock is None:
        raise HTTPException(status_code=404, detail="timed mock not found")
    return mock


def locked_attempt(session: Session, mock_id: UUID, user_id: UUID) -> TimedMockAttempt:
    attempt = session.scalar(select(TimedMockAttempt).where(
        TimedMockAttempt.mock_id == mock_id, TimedMockAttempt.user_id == user_id,
    ).with_for_update())
    if attempt is None:
        raise HTTPException(status_code=404, detail="mock attempt not found")
    return attempt


def grade(mock: TimedMock, attempt: TimedMockAttempt, now: datetime) -> None:
    if attempt.submitted_at is not None:
        return
    score = 0
    for index, question in enumerate(mock.questions):
        selected = attempt.answers.get(str(index), {}).get("optionId")
        if selected is not None:
            score += (
                mock.correct_points if selected == question["correctOptionId"]
                else -mock.incorrect_penalty
            )
    attempt.score = score
    attempt.submitted_at = min(now, ensure_utc(attempt.deadline_at))
    attempt.revision += 1


def finish_if_expired(mock: TimedMock, attempt: TimedMockAttempt, now: datetime) -> None:
    if now >= ensure_utc(attempt.deadline_at):
        grade(mock, attempt, now)


def attempt_view(mock: TimedMock, attempt: TimedMockAttempt, now: datetime) -> MockAttemptView:
    submitted = attempt.submitted_at is not None
    questions = []
    for index, question in enumerate(mock.questions):
        answer = attempt.answers.get(str(index), {})
        selected = answer.get("optionId")
        questions.append(MockQuestionView(
            index=index, stem=question["stem"], options=question["options"],
            selectedOptionId=selected, flagged=answer.get("flagged", False),
            correctOptionId=question["correctOptionId"] if submitted else None,
            explanation=question["explanation"] if submitted else None,
            correct=(selected == question["correctOptionId"]) if submitted and selected else None,
        ))
    return MockAttemptView(
        mock=summary(mock), status="SUBMITTED" if submitted else "IN_PROGRESS",
        startedAt=ensure_utc(attempt.started_at), deadlineAt=ensure_utc(attempt.deadline_at),
        serverTime=now, submittedAt=(
            ensure_utc(attempt.submitted_at) if attempt.submitted_at else None
        ),
        revision=attempt.revision, score=attempt.score,
        maximumScore=mock.correct_points * len(mock.questions) if submitted else None,
        questions=questions,
    )


@router.post(
    "/timed-mocks/{mock_id}/attempt", response_model=MockAttemptView,
    response_model_exclude_none=True,
)
def start_mock(
    mock_id: UUID, response: Response, firebase_user: dict = Depends(require_firebase_user),
) -> MockAttemptView:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        lock_transaction(session)
        user = active_user(session, firebase_user)
        mock = get_mock(session, mock_id, lock=True)
        visible_cycle(session, mock.cycle_id)
        ensure_users_not_blocked(session, user.id, mock.published_by)
        attempt = session.scalar(select(TimedMockAttempt).where(
            TimedMockAttempt.mock_id == mock.id, TimedMockAttempt.user_id == user.id,
        ).with_for_update())
        now = now_utc()
        if attempt is None:
            attempt = TimedMockAttempt(
                mock_id=mock.id, user_id=user.id, started_at=now,
                deadline_at=now + timedelta(seconds=mock.duration_seconds),
                answers={}, revision=0,
            )
            session.add(attempt)
        else:
            finish_if_expired(mock, attempt, now)
        session.commit()
        return attempt_view(mock, attempt, now)


@router.get(
    "/timed-mocks/{mock_id}/attempt", response_model=MockAttemptView,
    response_model_exclude_none=True,
)
def get_mock_attempt(
    mock_id: UUID, response: Response, firebase_user: dict = Depends(require_firebase_user),
) -> MockAttemptView:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        lock_transaction(session)
        user = active_user(session, firebase_user)
        mock = get_mock(session, mock_id)
        ensure_users_not_blocked(session, user.id, mock.published_by)
        attempt = locked_attempt(session, mock.id, user.id)
        now = now_utc()
        finish_if_expired(mock, attempt, now)
        session.commit()
        return attempt_view(mock, attempt, now)


@router.put(
    "/timed-mocks/{mock_id}/attempt/answers/{index}", response_model=MockAttemptView,
    response_model_exclude_none=True,
)
def save_answer(
    mock_id: UUID, index: int, request: AnswerUpdate, response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> MockAttemptView:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        lock_transaction(session)
        user = active_user(session, firebase_user)
        mock = get_mock(session, mock_id)
        ensure_users_not_blocked(session, user.id, mock.published_by)
        attempt = locked_attempt(session, mock.id, user.id)
        now = now_utc()
        finish_if_expired(mock, attempt, now)
        if attempt.submitted_at is None:
            if not 0 <= index < len(mock.questions):
                raise HTTPException(status_code=404, detail="question not found")
            if attempt.revision != request.revision:
                raise HTTPException(status_code=409, detail="attempt changed; reload it")
            if request.optionId is not None and request.optionId not in {
                option["id"] for option in mock.questions[index]["options"]
            }:
                raise HTTPException(status_code=422, detail="invalid option")
            answers = dict(attempt.answers)
            answers[str(index)] = {"optionId": request.optionId, "flagged": request.flagged}
            attempt.answers = answers
            attempt.revision += 1
        session.commit()
        return attempt_view(mock, attempt, now)


@router.post(
    "/timed-mocks/{mock_id}/attempt/submit", response_model=MockAttemptView,
    response_model_exclude_none=True,
)
def submit_mock(
    mock_id: UUID, response: Response, firebase_user: dict = Depends(require_firebase_user),
) -> MockAttemptView:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        lock_transaction(session)
        user = active_user(session, firebase_user)
        mock = get_mock(session, mock_id)
        ensure_users_not_blocked(session, user.id, mock.published_by)
        attempt = locked_attempt(session, mock.id, user.id)
        now = now_utc()
        grade(mock, attempt, now)
        session.commit()
        return attempt_view(mock, attempt, now)
