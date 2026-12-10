import hashlib
import json
from datetime import datetime, timezone
from typing import Literal, Optional
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session, aliased

from app.api.comments import moderator_user
from app.api.exams import public_cycle_conditions, public_track_conditions
from app.api.quizzes import active_user
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import (
    ExamAuthority,
    ExamCycle,
    ExamTrack,
    Question,
    QuestionAnswerKey,
    QuestionExamMap,
    QuestionReference,
    QuestionTopic,
    QuestionVersion,
    Quiz,
    SyllabusNode,
    SyllabusVersion,
    Topic,
    User,
)

router = APIRouter(tags=["creator studio"])


class DraftOption(BaseModel):
    id: str = Field(min_length=1, max_length=32, pattern=r"^[a-z][a-z0-9_-]*$")
    text: str = Field(min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def clean_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("option text cannot be blank")
        return cleaned


class CreatorDraftRequest(BaseModel):
    stem: str = Field(min_length=10, max_length=2000)
    options: list[DraftOption] = Field(min_length=2, max_length=6)
    correctOptionId: str = Field(min_length=1, max_length=32)
    explanation: str = Field(min_length=1, max_length=3000)
    language: Literal["en", "ta"] = "en"
    difficulty: Optional[Literal["BEGINNER", "INTERMEDIATE", "ADVANCED"]] = None
    sourceTitle: Optional[str] = Field(default=None, max_length=300)
    sourceUrl: Optional[str] = Field(default=None, max_length=2048)
    rightsStatement: Optional[str] = Field(default=None, max_length=1000)
    topicIds: Optional[list[UUID]] = Field(default=None, max_length=10)
    examNodeIds: Optional[list[UUID]] = Field(default=None, max_length=10)

    @field_validator("stem", "explanation")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("text cannot be blank")
        return cleaned

    @field_validator("sourceTitle", "rightsStatement")
    @classmethod
    def strip_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("sourceUrl")
    @classmethod
    def validate_source_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        parsed = urlsplit(cleaned)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("source URL must be a valid HTTPS URL")
        return cleaned

    @model_validator(mode="after")
    def validate_template(self) -> "CreatorDraftRequest":
        option_ids = [option.id for option in self.options]
        if len(set(option_ids)) != len(option_ids):
            raise ValueError("option IDs must be unique")
        if self.correctOptionId not in option_ids:
            raise ValueError("correct option must match one of the option IDs")
        if bool(self.sourceTitle) != bool(self.sourceUrl):
            raise ValueError("source title and URL must be supplied together")
        for ids in (self.topicIds, self.examNodeIds):
            if ids is not None and len(ids) != len(set(ids)):
                raise ValueError("category selections must be unique")
        return self


class DraftSubmissionRequest(BaseModel):
    rightsAttested: bool


class ReviewRequest(BaseModel):
    reviewNote: Optional[str] = Field(default=None, max_length=1000)
    approvedNodeIds: Optional[list[UUID]] = Field(default=None, max_length=10)

    @field_validator("reviewNote")
    @classmethod
    def strip_review_note(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("approvedNodeIds")
    @classmethod
    def unique_approved_nodes(cls, value: Optional[list[UUID]]) -> Optional[list[UUID]]:
        if value is not None and len(value) != len(set(value)):
            raise ValueError("approved exam topics must be unique")
        return value


class RejectionRequest(BaseModel):
    reviewNote: str = Field(min_length=5, max_length=1000)

    @field_validator("reviewNote")
    @classmethod
    def validate_review_note(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("rejection reason must contain at least five characters")
        return cleaned


class DraftTopic(BaseModel):
    id: UUID
    name: str
    active: bool


class DraftExamMapping(BaseModel):
    nodeId: UUID
    nodeTitle: str
    cycleId: UUID
    cycleTitle: str
    trackTitle: str
    syllabusVersion: int
    selectable: bool
    reviewState: str


class CreatorDraftResponse(BaseModel):
    quizId: UUID
    versionId: UUID
    status: str
    stem: str
    options: list[DraftOption]
    correctOptionId: Optional[str]
    explanation: Optional[str]
    language: str
    difficulty: Optional[str]
    sourceTitle: Optional[str]
    sourceUrl: Optional[str]
    rightsStatement: Optional[str]
    submittedAt: Optional[datetime]
    reviewedAt: Optional[datetime]
    reviewNotes: Optional[str]
    topics: list[DraftTopic]
    examMappings: list[DraftExamMapping]


class ReviewSubmissionResponse(CreatorDraftResponse):
    creatorId: UUID
    creatorLabel: str


def content_hash(request: CreatorDraftRequest) -> str:
    encoded = json.dumps(
        request.model_dump(mode="json", exclude={"topicIds", "examNodeIds"}),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def set_version_content(version: QuestionVersion, request: CreatorDraftRequest) -> None:
    version.question_type = "SINGLE_CHOICE"
    version.language = request.language
    version.stem = request.stem
    version.options = [option.model_dump() for option in request.options]
    version.difficulty = request.difficulty
    version.explanation = request.explanation
    version.rights_statement = request.rightsStatement
    version.content_hash = content_hash(request)


def add_reference(
    session: Session, version_id: UUID, request: CreatorDraftRequest
) -> None:
    if request.sourceTitle and request.sourceUrl:
        session.add(
            QuestionReference(
                question_version_id=version_id,
                title=request.sourceTitle,
                source_url=request.sourceUrl,
            )
        )


def replace_reference(
    session: Session, version_id: UUID, request: CreatorDraftRequest
) -> None:
    session.execute(
        delete(QuestionReference).where(QuestionReference.question_version_id == version_id)
    )
    add_reference(session, version_id, request)


def selectable_exam_nodes(session: Session, node_ids: list[UUID]) -> set[UUID]:
    if not node_ids:
        return set()
    child = aliased(SyllabusNode)
    return set(session.scalars(
        select(SyllabusNode.id)
        .join(SyllabusVersion, SyllabusVersion.id == SyllabusNode.version_id)
        .join(ExamCycle, ExamCycle.id == SyllabusVersion.cycle_id)
        .join(ExamTrack, ExamTrack.id == ExamCycle.track_id)
        .join(ExamAuthority, ExamAuthority.id == ExamTrack.authority_id)
        .where(
            SyllabusNode.id.in_(node_ids),
            SyllabusVersion.is_current.is_(True),
            SyllabusVersion.review_state == "APPROVED",
            *public_track_conditions(),
            *public_cycle_conditions(),
            ~exists(select(child.id).where(
                child.version_id == SyllabusNode.version_id,
                child.parent_id == SyllabusNode.id,
            )),
        )
    ).all())


def replace_categories(
    session: Session, version_id: UUID,
    topic_ids: Optional[list[UUID]], node_ids: Optional[list[UUID]],
) -> None:
    if topic_ids is not None:
        active = set(session.scalars(
            select(Topic.id).where(Topic.id.in_(topic_ids), Topic.active.is_(True))
        ).all())
        if active != set(topic_ids):
            raise HTTPException(status_code=422, detail="one or more social topics are unavailable")
        session.execute(
            delete(QuestionTopic).where(QuestionTopic.question_version_id == version_id)
        )
        session.add_all([
            QuestionTopic(question_version_id=version_id, topic_id=topic_id)
            for topic_id in topic_ids
        ])
    if node_ids is not None:
        if selectable_exam_nodes(session, node_ids) != set(node_ids):
            raise HTTPException(
                status_code=422, detail="one or more exam topics are unavailable or not leaves"
            )
        session.execute(
            delete(QuestionExamMap).where(QuestionExamMap.question_version_id == version_id)
        )
        session.add_all([
            QuestionExamMap(question_version_id=version_id, node_id=node_id, review_state="DRAFT")
            for node_id in node_ids
        ])


def creator_quiz(
    session: Session, user: User, quiz_id: UUID, *, lock: bool = False
) -> Quiz:
    statement = select(Quiz).where(Quiz.id == quiz_id, Quiz.author_id == user.id)
    if lock:
        statement = statement.with_for_update()
    quiz = session.scalar(statement)
    if quiz is None:
        raise HTTPException(status_code=404, detail="creator quiz not found")
    return quiz


def draft_response(
    session: Session, quiz: Quiz, version: QuestionVersion
) -> CreatorDraftResponse:
    answer_key = session.get(QuestionAnswerKey, version.id)
    reference = session.scalar(
        select(QuestionReference)
        .where(QuestionReference.question_version_id == version.id)
        .order_by(QuestionReference.id)
        .limit(1)
    )
    topics = session.scalars(
        select(Topic).join(QuestionTopic, QuestionTopic.topic_id == Topic.id)
        .where(QuestionTopic.question_version_id == version.id)
        .order_by(Topic.name, Topic.id)
    ).all()
    mappings = session.execute(
        select(QuestionExamMap, SyllabusNode, SyllabusVersion, ExamCycle, ExamTrack)
        .join(SyllabusNode, SyllabusNode.id == QuestionExamMap.node_id)
        .join(SyllabusVersion, SyllabusVersion.id == SyllabusNode.version_id)
        .join(ExamCycle, ExamCycle.id == SyllabusVersion.cycle_id)
        .join(ExamTrack, ExamTrack.id == ExamCycle.track_id)
        .where(QuestionExamMap.question_version_id == version.id)
        .order_by(ExamTrack.title, ExamCycle.title, SyllabusNode.title, SyllabusNode.id)
    ).all()
    selectable = selectable_exam_nodes(session, [node.id for _, node, *_ in mappings])
    return CreatorDraftResponse(
        quizId=quiz.id,
        versionId=version.id,
        status="PUBLISHED" if quiz.lifecycle == "PUBLISHED" else version.status,
        stem=version.stem,
        options=[DraftOption.model_validate(option) for option in version.options],
        correctOptionId=(
            answer_key.answer_data["option_ids"][0] if answer_key is not None else None
        ),
        explanation=version.explanation,
        language=version.language,
        difficulty=version.difficulty,
        sourceTitle=reference.title if reference else None,
        sourceUrl=reference.source_url if reference else None,
        rightsStatement=version.rights_statement,
        submittedAt=version.submitted_at,
        reviewedAt=version.reviewed_at,
        reviewNotes=version.review_notes,
        topics=[DraftTopic(id=topic.id, name=topic.name, active=topic.active) for topic in topics],
        examMappings=[
            DraftExamMapping(
                nodeId=node.id, nodeTitle=node.title, cycleId=cycle.id, cycleTitle=cycle.title,
                trackTitle=track.title, syllabusVersion=syllabus.version_number,
                selectable=node.id in selectable, reviewState=mapping.review_state,
            )
            for mapping, node, syllabus, cycle, track in mappings
        ],
    )


def create_version(
    session: Session,
    question_id: UUID,
    request: CreatorDraftRequest,
    *,
    version_number: int,
    supersedes_id: Optional[UUID] = None,
) -> QuestionVersion:
    version = QuestionVersion(
        question_id=question_id,
        version_number=version_number,
        question_type="SINGLE_CHOICE",
        language=request.language,
        stem=request.stem,
        options=[option.model_dump() for option in request.options],
        difficulty=request.difficulty,
        status="DRAFT",
        explanation=request.explanation,
        content_hash=content_hash(request),
        supersedes_id=supersedes_id,
        rights_statement=request.rightsStatement,
    )
    session.add(version)
    session.flush()
    session.add(
        QuestionAnswerKey(
            question_version_id=version.id,
            answer_data={"option_ids": [request.correctOptionId]},
        )
    )
    add_reference(session, version.id, request)
    replace_categories(session, version.id, request.topicIds, request.examNodeIds)
    return version


@router.get("/me/creator-drafts", response_model=list[CreatorDraftResponse])
def list_creator_drafts(
    response: Response,
    limit: int = Query(default=50, ge=1, le=100),
    firebase_user: dict = Depends(require_firebase_user),
) -> list[CreatorDraftResponse]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        rows = session.execute(
            select(Quiz, QuestionVersion)
            .join(QuestionVersion, Quiz.question_version_id == QuestionVersion.id)
            .where(Quiz.author_id == user.id)
            .order_by(QuestionVersion.created_at.desc(), Quiz.id)
            .limit(limit)
        ).all()
        return [draft_response(session, quiz, version) for quiz, version in rows]


@router.post("/me/creator-drafts", response_model=CreatorDraftResponse, status_code=201)
def create_creator_draft(
    request: CreatorDraftRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CreatorDraftResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        question = Question()
        session.add(question)
        session.flush()
        version = create_version(session, question.id, request, version_number=1)
        quiz = Quiz(
            author_id=user.id,
            lifecycle="DRAFT",
            visibility="PRIVATE",
            question_version_id=version.id,
        )
        session.add(quiz)
        session.commit()
        return draft_response(session, quiz, version)


@router.put("/me/creator-drafts/{quiz_id}", response_model=CreatorDraftResponse)
def update_creator_draft(
    quiz_id: UUID,
    request: CreatorDraftRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CreatorDraftResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        quiz = creator_quiz(session, user, quiz_id, lock=True)
        version = session.get(QuestionVersion, quiz.question_version_id)
        if version is None:
            raise HTTPException(status_code=500, detail="creator draft version is missing")
        if quiz.lifecycle != "DRAFT" or version.status != "DRAFT":
            raise HTTPException(status_code=409, detail="only private drafts can be edited")
        set_version_content(version, request)
        answer_key = session.get(QuestionAnswerKey, version.id)
        if answer_key is None:
            session.add(
                QuestionAnswerKey(
                    question_version_id=version.id,
                    answer_data={"option_ids": [request.correctOptionId]},
                )
            )
        else:
            answer_key.answer_data = {"option_ids": [request.correctOptionId]}
        replace_reference(session, version.id, request)
        replace_categories(session, version.id, request.topicIds, request.examNodeIds)
        session.commit()
        return draft_response(session, quiz, version)


@router.post("/me/creator-drafts/{quiz_id}/submit", response_model=CreatorDraftResponse)
def submit_creator_draft(
    quiz_id: UUID,
    request: DraftSubmissionRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CreatorDraftResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        quiz = creator_quiz(session, user, quiz_id, lock=True)
        version = session.get(QuestionVersion, quiz.question_version_id)
        if version is None:
            raise HTTPException(status_code=500, detail="creator draft version is missing")
        if quiz.lifecycle != "DRAFT" or version.status != "DRAFT":
            raise HTTPException(status_code=409, detail="only private drafts can be submitted")
        if not request.rightsAttested:
            raise HTTPException(status_code=422, detail="rights attestation is required")
        if not version.rights_statement or len(version.rights_statement.strip()) < 8:
            raise HTTPException(
                status_code=422,
                detail="add a rights and attribution statement before submitting",
            )
        submitted_at = datetime.now(timezone.utc)
        version.status = "SUBMITTED"
        version.submitted_at = submitted_at
        version.rights_attested_at = submitted_at
        quiz.lifecycle = "SUBMITTED"
        session.commit()
        return draft_response(session, quiz, version)


@router.post(
    "/me/creator-drafts/{quiz_id}/revise", response_model=CreatorDraftResponse
)
def revise_rejected_draft(
    quiz_id: UUID,
    request: CreatorDraftRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CreatorDraftResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        quiz = creator_quiz(session, user, quiz_id, lock=True)
        previous = session.get(QuestionVersion, quiz.question_version_id)
        if previous is None:
            raise HTTPException(status_code=500, detail="creator draft version is missing")
        if quiz.lifecycle != "REJECTED" or previous.status != "REJECTED":
            raise HTTPException(status_code=409, detail="only rejected submissions can be revised")
        version = create_version(
            session,
            previous.question_id,
            request,
            version_number=previous.version_number + 1,
            supersedes_id=previous.id,
        )
        if request.topicIds is None:
            previous_topics = session.scalars(select(QuestionTopic.topic_id).where(
                QuestionTopic.question_version_id == previous.id
            )).all()
            session.add_all([
                QuestionTopic(question_version_id=version.id, topic_id=topic_id)
                for topic_id in previous_topics
            ])
        if request.examNodeIds is None:
            previous_nodes = session.scalars(select(QuestionExamMap.node_id).where(
                QuestionExamMap.question_version_id == previous.id
            )).all()
            session.add_all([
                QuestionExamMap(
                    question_version_id=version.id, node_id=node_id, review_state="DRAFT"
                )
                for node_id in previous_nodes
            ])
        quiz.question_version_id = version.id
        quiz.lifecycle = "DRAFT"
        quiz.visibility = "PRIVATE"
        session.commit()
        return draft_response(session, quiz, version)


@router.get(
    "/admin/creator-submissions",
    response_model=list[ReviewSubmissionResponse],
)
def list_creator_submissions(
    response: Response,
    limit: int = Query(default=20, ge=1, le=50),
    firebase_user: dict = Depends(require_firebase_user),
) -> list[ReviewSubmissionResponse]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        moderator_user(session, firebase_user)
        rows = session.execute(
            select(Quiz, QuestionVersion, User)
            .join(QuestionVersion, Quiz.question_version_id == QuestionVersion.id)
            .join(User, User.id == Quiz.author_id)
            .where(Quiz.lifecycle == "SUBMITTED", QuestionVersion.status == "SUBMITTED")
            .order_by(QuestionVersion.submitted_at, QuestionVersion.id)
            .limit(limit)
        ).all()
        return [
            ReviewSubmissionResponse(
                **draft_response(session, quiz, version).model_dump(),
                creatorId=user.id,
                creatorLabel=f"Learner-{user.id.hex[:6]}",
            )
            for quiz, version, user in rows
        ]


def submitted_version(
    session: Session, version_id: UUID
) -> tuple[QuestionVersion, Quiz]:
    version = session.scalar(
        select(QuestionVersion)
        .where(QuestionVersion.id == version_id)
        .with_for_update()
    )
    if version is None or version.status != "SUBMITTED":
        raise HTTPException(status_code=409, detail="submission is no longer pending review")
    quiz = session.scalar(
        select(Quiz)
        .where(Quiz.question_version_id == version.id, Quiz.lifecycle == "SUBMITTED")
        .with_for_update()
    )
    if quiz is None:
        raise HTTPException(status_code=409, detail="submission is no longer pending review")
    return version, quiz


@router.post(
    "/admin/creator-submissions/{version_id}/approve",
    response_model=CreatorDraftResponse,
)
def approve_creator_submission(
    version_id: UUID,
    request: ReviewRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CreatorDraftResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        reviewer = moderator_user(session, firebase_user)
        version, quiz = submitted_version(session, version_id)
        if quiz.author_id == reviewer.id:
            raise HTTPException(status_code=403, detail="cannot review your own submission")
        mappings = session.scalars(select(QuestionExamMap).where(
            QuestionExamMap.question_version_id == version.id
        )).all()
        proposed = {mapping.node_id for mapping in mappings}
        if proposed and request.approvedNodeIds is None:
            raise HTTPException(
                status_code=422, detail="choose approved exam topics, or explicitly select none"
            )
        approved = set(request.approvedNodeIds or [])
        if not approved.issubset(proposed):
            raise HTTPException(status_code=422, detail="approved exam topics must be proposed")
        if selectable_exam_nodes(session, list(approved)) != approved:
            raise HTTPException(
                status_code=409, detail="an approved exam topic is no longer available"
            )
        reviewed_at = datetime.now(timezone.utc)
        for mapping in mappings:
            if mapping.node_id in approved:
                mapping.review_state = "APPROVED"
                mapping.reviewed_by = reviewer.id
                mapping.reviewed_at = reviewed_at
        version.status = "APPROVED"
        version.reviewed_by = reviewer.id
        version.reviewed_at = reviewed_at
        version.approved_at = reviewed_at
        version.review_notes = request.reviewNote
        quiz.lifecycle = "PUBLISHED"
        quiz.visibility = "PUBLIC"
        session.commit()
        return draft_response(session, quiz, version)


@router.post(
    "/admin/creator-submissions/{version_id}/reject",
    response_model=CreatorDraftResponse,
)
def reject_creator_submission(
    version_id: UUID,
    request: RejectionRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CreatorDraftResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        reviewer = moderator_user(session, firebase_user)
        version, quiz = submitted_version(session, version_id)
        if quiz.author_id == reviewer.id:
            raise HTTPException(status_code=403, detail="cannot review your own submission")
        version.status = "REJECTED"
        version.reviewed_by = reviewer.id
        version.reviewed_at = datetime.now(timezone.utc)
        version.review_notes = request.reviewNote
        quiz.lifecycle = "REJECTED"
        quiz.visibility = "PRIVATE"
        session.commit()
        return draft_response(session, quiz, version)
