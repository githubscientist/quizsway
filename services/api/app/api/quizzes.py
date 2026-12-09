from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import QuestionAnswerKey, QuestionVersion, Quiz, QuizAttempt, User
from app.safety import ensure_users_not_blocked

router = APIRouter(prefix="/quizzes", tags=["quizzes"])


class SubmitRequest(BaseModel):
    questionVersionId: UUID
    optionId: str = Field(min_length=1, max_length=64)
    idempotencyKey: str = Field(min_length=8, max_length=128)


class OptionResponse(BaseModel):
    id: str
    text: str


class QuizResponse(BaseModel):
    id: UUID
    authorId: Optional[UUID]
    authorLabel: Optional[str]
    questionId: UUID
    questionVersionId: UUID
    stem: str
    options: list[OptionResponse]
    isDemo: bool


class AttemptResponse(BaseModel):
    attemptId: UUID
    questionVersionId: UUID
    selectedOptionId: str
    correct: bool
    explanation: Optional[str]
    idempotentReplay: bool


def public_question_condition():
    return and_(
        Quiz.visibility == "PUBLIC",
        or_(
            and_(Quiz.lifecycle == "PUBLISHED", QuestionVersion.status == "APPROVED"),
            and_(Quiz.lifecycle == "DEMO", QuestionVersion.status == "DEMO"),
        ),
    )


def quiz_response(quiz: Quiz, question: QuestionVersion) -> QuizResponse:
    return QuizResponse(
        id=quiz.id,
        authorId=quiz.author_id,
        authorLabel=f"Learner-{quiz.author_id.hex[:6]}" if quiz.author_id else None,
        questionId=question.question_id,
        questionVersionId=question.id,
        stem=question.stem,
        options=[OptionResponse(id=option["id"], text=option["text"])
                 for option in question.options],
        isDemo=quiz.lifecycle == "DEMO",
    )


def published_question(session: Session, quiz_id: UUID) -> tuple[Quiz, QuestionVersion]:
    result = session.execute(
        select(Quiz, QuestionVersion)
        .join(QuestionVersion, Quiz.question_version_id == QuestionVersion.id)
        .where(Quiz.id == quiz_id, public_question_condition())
    ).first()
    if result is None:
        raise HTTPException(status_code=404, detail="quiz not found")
    return result[0], result[1]


def active_user(session: Session, firebase_user: dict) -> User:
    user = session.scalar(select(User).where(User.firebase_uid == firebase_user["uid"]))
    if user is None:
        raise HTTPException(status_code=401, detail="bootstrap the user first")
    if user.state != "ACTIVE":
        raise HTTPException(status_code=403, detail="account is not active")
    return user


def result_for(attempt: QuizAttempt, question: QuestionVersion, replay: bool) -> AttemptResponse:
    return AttemptResponse(
        attemptId=attempt.id,
        questionVersionId=attempt.question_version_id,
        selectedOptionId=attempt.response["optionId"],
        correct=attempt.is_correct,
        explanation=question.explanation,
        idempotentReplay=replay,
    )


@router.get("/{quiz_id}", response_model=QuizResponse)
def get_quiz(quiz_id: UUID) -> QuizResponse:
    with Session(get_engine(settings.database_url)) as session:
        quiz, question = published_question(session, quiz_id)
        return quiz_response(quiz, question)


@router.get("/{quiz_id}/attempt", response_model=AttemptResponse)
def get_attempt(
    quiz_id: UUID, firebase_user: dict = Depends(require_firebase_user)
) -> AttemptResponse:
    with Session(get_engine(settings.database_url)) as session:
        _, question = published_question(session, quiz_id)
        user = active_user(session, firebase_user)
        attempt = session.scalar(select(QuizAttempt).where(
            QuizAttempt.user_id == user.id,
            QuizAttempt.question_version_id == question.id,
        ))
        if attempt is None:
            raise HTTPException(status_code=404, detail="attempt not found")
        return result_for(attempt, question, False)


def existing_result(
    session: Session, user_id: UUID, quiz_id: UUID, request: SubmitRequest
) -> Optional[AttemptResponse]:
    attempts = session.scalars(select(QuizAttempt).where(
        QuizAttempt.user_id == user_id,
        or_(
            QuizAttempt.idempotency_key == request.idempotencyKey,
            QuizAttempt.question_version_id == request.questionVersionId,
        ),
    )).all()
    existing = next((item for item in attempts if item.idempotency_key == request.idempotencyKey),
                    None)
    if existing is not None:
        if (existing.quiz_id != quiz_id or existing.question_version_id != request.questionVersionId
                or existing.response.get("optionId") != request.optionId):
            raise HTTPException(status_code=409, detail="idempotency key already used")
        question = session.get(QuestionVersion, existing.question_version_id)
        if question is None:
            raise HTTPException(status_code=500, detail="attempt question is missing")
        return result_for(existing, question, True)
    if attempts:
        raise HTTPException(status_code=409, detail="first attempt already recorded")
    return None


@router.post("/{quiz_id}/attempt", response_model=AttemptResponse)
def submit_attempt(
    quiz_id: UUID, request: SubmitRequest,
    firebase_user: dict = Depends(require_firebase_user),
) -> AttemptResponse:
    with Session(get_engine(settings.database_url)) as session:
        quiz, question = published_question(session, quiz_id)
        user = active_user(session, firebase_user)
        if request.questionVersionId != question.id:
            raise HTTPException(status_code=409, detail="question version does not match quiz")
        replay = existing_result(session, user.id, quiz_id, request)
        if replay is not None:
            return replay
        ensure_users_not_blocked(session, user.id, quiz.author_id)
        if request.optionId not in {option["id"] for option in question.options}:
            raise HTTPException(status_code=400, detail="invalid option")
        key = session.get(QuestionAnswerKey, question.id)
        if key is None:
            raise HTTPException(status_code=500, detail="answer key is missing")
        attempt = QuizAttempt(
            user_id=user.id,
            quiz_id=quiz_id,
            question_version_id=question.id,
            status="GRADED",
            is_correct=request.optionId in key.answer_data["option_ids"],
            response={"optionId": request.optionId},
            idempotency_key=request.idempotencyKey,
        )
        session.add(attempt)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            replay = existing_result(session, user.id, quiz_id, request)
            if replay is not None:
                return replay
            raise
        session.refresh(attempt)
        return result_for(attempt, question, False)
