from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.comments import moderator_user
from app.api.quizzes import active_user
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import (
    ExamAuthority,
    ExamCycle,
    ExamCycleNoticeHistory,
    ExamTrack,
    SyllabusVersion,
    UserExamGoal,
)

router = APIRouter(tags=["exams"])

PUBLIC_CYCLE_STATUSES = (
    "ANNOUNCED", "APPLICATION_OPEN", "APPLICATION_CLOSED", "PREPARATION", "EXAM_NEAR",
    "POSTPONED", "CANCELLED", "EXAM_HELD", "ANSWER_KEY", "RESULT", "ARCHIVED", "PLANNED",
)
CycleStatus = Literal[
    "PLANNED", "ANNOUNCED", "APPLICATION_OPEN", "APPLICATION_CLOSED", "PREPARATION",
    "EXAM_NEAR", "POSTPONED", "CANCELLED", "EXAM_HELD", "ANSWER_KEY", "RESULT", "ARCHIVED",
]


class CycleResponse(BaseModel):
    id: UUID
    title: str
    status: str
    timezone: str
    datePrecision: str
    dateCertainty: Literal["UNKNOWN", "TENTATIVE", "CONFIRMED"]
    examStart: Optional[date]
    examEnd: Optional[date]
    sourceUrl: str
    sourcePublishedOn: Optional[date]
    sourceRetrievedAt: Optional[datetime]
    sourceSha256: Optional[str]
    verifiedAt: datetime
    currentSyllabusVersionId: Optional[UUID]


class CycleNoticeHistoryResponse(BaseModel):
    id: UUID
    status: str
    datePrecision: str
    dateCertainty: Literal["UNKNOWN", "TENTATIVE", "CONFIRMED"]
    examStart: Optional[date]
    examEnd: Optional[date]
    sourceUrl: str
    sourcePublishedOn: Optional[date]
    sourceRetrievedAt: datetime
    sourceSha256: Optional[str]
    verifiedAt: datetime
    reviewedAt: datetime
    correctionReason: Optional[str]


class AdminCycleNoticeHistoryResponse(CycleNoticeHistoryResponse):
    reviewedBy: UUID


class AdminCycleResponse(BaseModel):
    id: UUID
    trackSlug: str
    trackTitle: str
    title: str
    status: str
    timezone: str
    datePrecision: str
    dateCertainty: Literal["UNKNOWN", "TENTATIVE", "CONFIRMED"]
    examStart: Optional[date]
    examEnd: Optional[date]
    sourceUrl: str
    sourcePublishedOn: Optional[date]
    sourceRetrievedAt: Optional[datetime]
    sourceSha256: Optional[str]
    verifiedAt: datetime
    reviewedBy: UUID
    reviewedAt: datetime


class CycleNoticeUpdate(BaseModel):
    status: CycleStatus
    datePrecision: Literal["UNKNOWN", "DAY"]
    dateCertainty: Literal["UNKNOWN", "TENTATIVE", "CONFIRMED"]
    examStart: Optional[date] = None
    examEnd: Optional[date] = None
    sourceUrl: str = Field(min_length=8, max_length=2000)
    sourcePublishedOn: Optional[date] = None
    sourceRetrievedAt: datetime
    sourceSha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    correctionReason: Optional[str] = Field(default=None, max_length=500)


class TrackResponse(BaseModel):
    id: UUID
    slug: str
    title: str
    aliases: list[str]
    country: str
    languages: list[str]
    authority: str
    officialUrl: str
    cycles: list[CycleResponse]


class CatalogueResponse(BaseModel):
    items: list[TrackResponse]
    nextCursor: Optional[str]


class GoalUpdate(BaseModel):
    preferredLanguage: Optional[str] = Field(default=None, min_length=1, max_length=16)


class GoalResponse(BaseModel):
    cycleId: UUID
    active: bool
    preferredLanguage: Optional[str]


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def public_track_conditions():
    return (
        ExamAuthority.active.is_(True),
        ExamTrack.status == "PUBLISHED",
        ExamTrack.audience_scope == "ADULT",
    )


def public_cycle_conditions():
    return (
        ExamCycle.review_state == "APPROVED",
        ExamCycle.status.in_(PUBLIC_CYCLE_STATUSES),
        ExamCycle.source_url.is_not(None),
        ExamCycle.verified_at.is_not(None),
    )


def cycle_response(cycle: ExamCycle, syllabus_id: Optional[UUID] = None) -> CycleResponse:
    if cycle.source_url is None or cycle.verified_at is None:
        raise ValueError("A published exam cycle must have a verified source")
    return CycleResponse(
        id=cycle.id, title=cycle.title, status=cycle.status, timezone=cycle.timezone,
        datePrecision=cycle.date_precision, dateCertainty=cycle.date_certainty,
        examStart=cycle.exam_start, examEnd=cycle.exam_end,
        sourceUrl=cycle.source_url, sourcePublishedOn=cycle.source_published_on,
        sourceRetrievedAt=(
            ensure_utc(cycle.source_retrieved_at) if cycle.source_retrieved_at else None
        ),
        sourceSha256=cycle.source_sha256, verifiedAt=ensure_utc(cycle.verified_at),
        currentSyllabusVersionId=syllabus_id,
    )


def admin_cycle_response(cycle: ExamCycle, track: ExamTrack) -> AdminCycleResponse:
    if (
        cycle.source_url is None
        or cycle.verified_at is None
        or cycle.reviewed_by is None
        or cycle.reviewed_at is None
    ):
        raise ValueError("An approved exam cycle must have verified review metadata")
    return AdminCycleResponse(
        id=cycle.id, trackSlug=track.slug, trackTitle=track.title, title=cycle.title,
        status=cycle.status, timezone=cycle.timezone, datePrecision=cycle.date_precision,
        dateCertainty=cycle.date_certainty, examStart=cycle.exam_start, examEnd=cycle.exam_end,
        sourceUrl=cycle.source_url, sourcePublishedOn=cycle.source_published_on,
        sourceRetrievedAt=(
            ensure_utc(cycle.source_retrieved_at) if cycle.source_retrieved_at else None
        ),
        sourceSha256=cycle.source_sha256, verifiedAt=ensure_utc(cycle.verified_at),
        reviewedBy=cycle.reviewed_by, reviewedAt=ensure_utc(cycle.reviewed_at),
    )


def cycle_filter_conditions(
    status: Optional[CycleStatus], followed_by: Optional[UUID]
) -> list:
    conditions = list(public_cycle_conditions())
    if status is not None:
        conditions.append(ExamCycle.status == status)
    if followed_by is not None:
        conditions.append(exists(select(UserExamGoal.id).where(
            UserExamGoal.cycle_id == ExamCycle.id,
            UserExamGoal.user_id == followed_by,
            UserExamGoal.active.is_(True),
        )))
    return conditions


def track_responses(
    session: Session, rows: list, *,
    status: Optional[CycleStatus] = None, followed_by: Optional[UUID] = None,
) -> list[TrackResponse]:
    track_ids = [track.id for track, _ in rows]
    cycles = session.scalars(
        select(ExamCycle).where(
            ExamCycle.track_id.in_(track_ids), *cycle_filter_conditions(status, followed_by)
        ).order_by(ExamCycle.title, ExamCycle.id)
    ).all()
    current_versions = dict(session.execute(select(
        SyllabusVersion.cycle_id, SyllabusVersion.id
    ).where(
        SyllabusVersion.cycle_id.in_([cycle.id for cycle in cycles]),
        SyllabusVersion.is_current.is_(True),
        SyllabusVersion.review_state == "APPROVED",
    )).all())
    by_track: dict[UUID, list[CycleResponse]] = {track_id: [] for track_id in track_ids}
    for cycle in cycles:
        by_track[cycle.track_id].append(cycle_response(cycle, current_versions.get(cycle.id)))
    return [
        TrackResponse(
            id=track.id, slug=track.slug, title=track.title, aliases=track.aliases,
            country=authority.country, languages=track.languages, authority=authority.name,
            officialUrl=authority.official_url, cycles=by_track[track.id],
        )
        for track, authority in rows
    ]


def visible_cycle(session: Session, cycle_id: UUID) -> tuple[ExamCycle, ExamTrack]:
    row = session.execute(
        select(ExamCycle, ExamTrack)
        .join(ExamTrack, ExamCycle.track_id == ExamTrack.id)
        .join(ExamAuthority, ExamTrack.authority_id == ExamAuthority.id)
        .where(
            ExamCycle.id == cycle_id, *public_track_conditions(), *public_cycle_conditions()
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="exam cycle not found")
    return row[0], row[1]


def exam_catalogue(
    session: Session, q: Optional[str], country: Optional[str],
    status: Optional[CycleStatus], cursor: Optional[str], limit: int,
    followed_by: Optional[UUID] = None,
) -> CatalogueResponse:
    query = (
        select(ExamTrack, ExamAuthority)
        .join(ExamAuthority, ExamTrack.authority_id == ExamAuthority.id)
        .where(*public_track_conditions())
    )
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        query = query.where(or_(
            ExamTrack.title.ilike(pattern, escape="\\"),
            ExamTrack.slug.ilike(pattern, escape="\\"),
            cast(ExamTrack.aliases, String).ilike(pattern, escape="\\"),
            ExamAuthority.name.ilike(pattern, escape="\\"),
        ))
    if country:
        query = query.where(ExamAuthority.country == country.upper())
    if status is not None or followed_by is not None:
        query = query.where(exists(select(ExamCycle.id).where(
            ExamCycle.track_id == ExamTrack.id, *cycle_filter_conditions(status, followed_by)
        )))
    if cursor:
        query = query.where(ExamTrack.slug > cursor)
    rows = session.execute(query.order_by(ExamTrack.slug).limit(limit + 1)).all()
    page = rows[:limit]
    return CatalogueResponse(
        items=track_responses(session, page, status=status, followed_by=followed_by),
        nextCursor=page[-1][0].slug if len(rows) > limit else None,
    )


@router.get("/exams", response_model=CatalogueResponse)
def list_exams(
    q: Optional[str] = Query(default=None, max_length=100),
    country: Optional[str] = Query(default=None, min_length=2, max_length=2),
    status: Optional[CycleStatus] = None,
    cursor: Optional[str] = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=50),
) -> CatalogueResponse:
    with Session(get_engine(settings.database_url)) as session:
        return exam_catalogue(session, q, country, status, cursor, limit)


@router.get("/me/exams", response_model=CatalogueResponse)
def list_followed_exams(
    response: Response,
    q: Optional[str] = Query(default=None, max_length=100),
    country: Optional[str] = Query(default=None, min_length=2, max_length=2),
    status: Optional[CycleStatus] = None,
    cursor: Optional[str] = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=50),
    firebase_user: dict = Depends(require_firebase_user),
) -> CatalogueResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        return exam_catalogue(session, q, country, status, cursor, limit, followed_by=user.id)


@router.get("/exams/{slug}", response_model=TrackResponse)
def get_exam(slug: str) -> TrackResponse:
    with Session(get_engine(settings.database_url)) as session:
        row = session.execute(
            select(ExamTrack, ExamAuthority)
            .join(ExamAuthority, ExamTrack.authority_id == ExamAuthority.id)
            .where(ExamTrack.slug == slug, *public_track_conditions())
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="exam not found")
        return track_responses(session, [row])[0]


@router.get("/exam-cycles/{cycle_id}", response_model=CycleResponse)
def get_cycle(cycle_id: UUID) -> CycleResponse:
    with Session(get_engine(settings.database_url)) as session:
        cycle, _ = visible_cycle(session, cycle_id)
        syllabus_id = session.scalar(select(SyllabusVersion.id).where(
            SyllabusVersion.cycle_id == cycle.id,
            SyllabusVersion.is_current.is_(True),
            SyllabusVersion.review_state == "APPROVED",
        ))
        return cycle_response(cycle, syllabus_id)


@router.get(
    "/exam-cycles/{cycle_id}/history",
    response_model=list[CycleNoticeHistoryResponse],
)
def get_cycle_notice_history(
    cycle_id: UUID, response: Response
) -> list[CycleNoticeHistoryResponse]:
    response.headers["Cache-Control"] = "public, max-age=60"
    with Session(get_engine(settings.database_url)) as session:
        visible_cycle(session, cycle_id)
        history = session.scalars(
            select(ExamCycleNoticeHistory)
            .where(ExamCycleNoticeHistory.cycle_id == cycle_id)
            .order_by(ExamCycleNoticeHistory.reviewed_at, ExamCycleNoticeHistory.id)
        ).all()
        return [
            CycleNoticeHistoryResponse(
                id=entry.id, status=entry.status, datePrecision=entry.date_precision,
                dateCertainty=entry.date_certainty, examStart=entry.exam_start,
                examEnd=entry.exam_end, sourceUrl=entry.source_url,
                sourcePublishedOn=entry.source_published_on,
                sourceRetrievedAt=ensure_utc(entry.source_retrieved_at),
                sourceSha256=entry.source_sha256, verifiedAt=ensure_utc(entry.verified_at),
                reviewedAt=ensure_utc(entry.reviewed_at),
                correctionReason=entry.correction_reason,
            )
            for entry in history
        ]


@router.get(
    "/admin/exam-cycles/{cycle_id}/history",
    response_model=list[AdminCycleNoticeHistoryResponse],
)
def get_admin_cycle_notice_history(
    cycle_id: UUID,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> list[AdminCycleNoticeHistoryResponse]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        moderator_user(session, firebase_user)
        cycle = session.get(ExamCycle, cycle_id)
        if cycle is None or cycle.review_state != "APPROVED":
            raise HTTPException(status_code=404, detail="approved exam cycle not found")
        history = session.scalars(
            select(ExamCycleNoticeHistory)
            .where(ExamCycleNoticeHistory.cycle_id == cycle_id)
            .order_by(ExamCycleNoticeHistory.reviewed_at, ExamCycleNoticeHistory.id)
        ).all()
        return [
            AdminCycleNoticeHistoryResponse(
                id=entry.id, status=entry.status, datePrecision=entry.date_precision,
                dateCertainty=entry.date_certainty, examStart=entry.exam_start,
                examEnd=entry.exam_end, sourceUrl=entry.source_url,
                sourcePublishedOn=entry.source_published_on,
                sourceRetrievedAt=ensure_utc(entry.source_retrieved_at),
                sourceSha256=entry.source_sha256, verifiedAt=ensure_utc(entry.verified_at),
                reviewedAt=ensure_utc(entry.reviewed_at),
                correctionReason=entry.correction_reason,
                reviewedBy=entry.reviewed_by,
            )
            for entry in history
        ]


@router.get("/admin/exam-cycles", response_model=list[AdminCycleResponse])
def list_admin_cycles(
    response: Response, firebase_user: dict = Depends(require_firebase_user)
) -> list[AdminCycleResponse]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        moderator_user(session, firebase_user)
        rows = session.execute(
            select(ExamCycle, ExamTrack)
            .join(ExamTrack, ExamCycle.track_id == ExamTrack.id)
            .where(ExamCycle.review_state == "APPROVED")
            .order_by(ExamTrack.title, ExamCycle.title, ExamCycle.id)
        ).all()
        return [admin_cycle_response(cycle, track) for cycle, track in rows]


@router.put(
    "/admin/exam-cycles/{cycle_id}/notice",
    response_model=AdminCycleResponse,
)
def update_exam_cycle_notice(
    cycle_id: UUID,
    request: CycleNoticeUpdate,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> AdminCycleResponse:
    response.headers["Cache-Control"] = "private, no-store"
    source_url = request.sourceUrl.strip()
    parsed_source = urlsplit(source_url)
    if parsed_source.scheme != "https" or not parsed_source.netloc:
        raise HTTPException(status_code=422, detail="source URL must be a valid HTTPS URL")
    if request.examEnd and not request.examStart:
        raise HTTPException(status_code=422, detail="exam end requires an exam start")
    if request.examStart and request.datePrecision != "DAY":
        raise HTTPException(status_code=422, detail="dated cycles require day precision")
    if not request.examStart and request.datePrecision != "UNKNOWN":
        raise HTTPException(status_code=422, detail="unknown dates require unknown precision")
    if request.examEnd and request.examEnd < request.examStart:
        raise HTTPException(status_code=422, detail="exam end cannot precede exam start")
    if request.dateCertainty != "UNKNOWN" and not request.examStart:
        raise HTTPException(status_code=422, detail="dated certainty requires an exam start")
    if request.sourceRetrievedAt.tzinfo is None or request.sourceRetrievedAt.utcoffset() is None:
        raise HTTPException(status_code=422, detail="source retrieval time must include a timezone")

    now = datetime.now(timezone.utc)
    retrieved_at = request.sourceRetrievedAt.astimezone(timezone.utc)
    if retrieved_at > now + timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="source retrieval time cannot be in the future")
    if request.sourcePublishedOn and request.sourcePublishedOn > retrieved_at.date():
        raise HTTPException(
            status_code=422, detail="source publication date cannot follow retrieval time"
        )

    with Session(get_engine(settings.database_url)) as session:
        reviewer = moderator_user(session, firebase_user)
        cycle = session.get(ExamCycle, cycle_id)
        if cycle is None or cycle.review_state != "APPROVED":
            raise HTTPException(status_code=404, detail="approved exam cycle not found")
        track = session.get(ExamTrack, cycle.track_id)
        if track is None:
            raise HTTPException(status_code=404, detail="exam track not found")

        updated_fields = (
            cycle.status != request.status
            or cycle.date_precision != request.datePrecision
            or cycle.date_certainty != request.dateCertainty
            or cycle.exam_start != request.examStart
            or cycle.exam_end != request.examEnd
            or cycle.source_url != source_url
            or cycle.source_published_on != request.sourcePublishedOn
            or cycle.source_sha256 != request.sourceSha256
        )
        correction_reason = request.correctionReason.strip() if request.correctionReason else ""
        if updated_fields and len(correction_reason) < 5:
            raise HTTPException(
                status_code=422,
                detail="a correction reason of at least five characters is required for changes",
            )

        cycle.status = request.status
        cycle.date_precision = request.datePrecision
        cycle.date_certainty = request.dateCertainty
        cycle.exam_start = request.examStart
        cycle.exam_end = request.examEnd
        cycle.source_url = source_url
        cycle.source_published_on = request.sourcePublishedOn
        cycle.source_retrieved_at = retrieved_at
        cycle.source_sha256 = request.sourceSha256
        cycle.verified_at = now
        cycle.reviewed_by = reviewer.id
        cycle.reviewed_at = now
        session.add(ExamCycleNoticeHistory(
            cycle_id=cycle.id,
            status=cycle.status,
            date_precision=cycle.date_precision,
            date_certainty=cycle.date_certainty,
            exam_start=cycle.exam_start,
            exam_end=cycle.exam_end,
            source_url=source_url,
            source_published_on=cycle.source_published_on,
            source_retrieved_at=retrieved_at,
            source_sha256=cycle.source_sha256,
            verified_at=now,
            reviewed_by=reviewer.id,
            reviewed_at=now,
            correction_reason=correction_reason or None,
        ))
        session.commit()
        return admin_cycle_response(cycle, track)


@router.get("/me/exam-goals", response_model=list[GoalResponse])
def get_goals(
    response: Response, firebase_user: dict = Depends(require_firebase_user)
) -> list[GoalResponse]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        goals = session.scalars(
            select(UserExamGoal)
            .join(ExamCycle, UserExamGoal.cycle_id == ExamCycle.id)
            .join(ExamTrack, ExamCycle.track_id == ExamTrack.id)
            .join(ExamAuthority, ExamTrack.authority_id == ExamAuthority.id)
            .where(
                UserExamGoal.user_id == user.id, UserExamGoal.active.is_(True),
                *public_track_conditions(), *public_cycle_conditions(),
            )
            .order_by(UserExamGoal.created_at, UserExamGoal.id)
        ).all()
        return [
            GoalResponse(cycleId=goal.cycle_id, active=True,
                         preferredLanguage=goal.preferred_language)
            for goal in goals
        ]


@router.put("/me/exam-goals/{cycle_id}", response_model=GoalResponse)
def follow_exam(
    cycle_id: UUID, request: GoalUpdate, response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> GoalResponse:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        _, track = visible_cycle(session, cycle_id)
        if request.preferredLanguage and request.preferredLanguage not in track.languages:
            raise HTTPException(status_code=422, detail="language not available for this exam")
        query = select(UserExamGoal).where(
            UserExamGoal.user_id == user.id, UserExamGoal.cycle_id == cycle_id
        )
        goal = session.scalar(query)
        if goal is None:
            goal = UserExamGoal(user_id=user.id, cycle_id=cycle_id)
            session.add(goal)
        goal.active = True
        goal.preferred_language = request.preferredLanguage
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            goal = session.scalar(query)
            if goal is None:
                raise
            goal.active = True
            goal.preferred_language = request.preferredLanguage
            session.commit()
        return GoalResponse(cycleId=cycle_id, active=True,
                            preferredLanguage=goal.preferred_language)


@router.delete("/me/exam-goals/{cycle_id}", status_code=204)
def unfollow_exam(
    cycle_id: UUID, firebase_user: dict = Depends(require_firebase_user),
) -> Response:
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        goal = session.scalar(select(UserExamGoal).where(
            UserExamGoal.user_id == user.id, UserExamGoal.cycle_id == cycle_id
        ))
        if goal is not None and goal.active:
            goal.active = False
            session.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})
