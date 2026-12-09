from datetime import date, datetime
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.quizzes import active_user
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import ExamAuthority, ExamCycle, ExamTrack, SyllabusVersion, UserExamGoal

router = APIRouter(tags=["exams"])

PUBLIC_CYCLE_STATUSES = (
    "ANNOUNCED", "APPLICATION_OPEN", "APPLICATION_CLOSED", "PREPARATION", "EXAM_NEAR",
    "POSTPONED", "CANCELLED", "EXAM_HELD", "ANSWER_KEY", "RESULT", "ARCHIVED", "PLANNED",
)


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
    verifiedAt: datetime
    currentSyllabusVersionId: Optional[UUID]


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
        sourceUrl=cycle.source_url, verifiedAt=cycle.verified_at,
        currentSyllabusVersionId=syllabus_id,
    )


def track_responses(session: Session, rows: list) -> list[TrackResponse]:
    track_ids = [track.id for track, _ in rows]
    cycles = session.scalars(
        select(ExamCycle).where(
            ExamCycle.track_id.in_(track_ids), *public_cycle_conditions()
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


@router.get("/exams", response_model=CatalogueResponse)
def list_exams(
    q: Optional[str] = Query(default=None, max_length=100),
    country: Optional[str] = Query(default=None, min_length=2, max_length=2),
    cursor: Optional[str] = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=50),
) -> CatalogueResponse:
    with Session(get_engine(settings.database_url)) as session:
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
        if cursor:
            query = query.where(ExamTrack.slug > cursor)
        rows = session.execute(query.order_by(ExamTrack.slug).limit(limit + 1)).all()
        page = rows[:limit]
        return CatalogueResponse(
            items=track_responses(session, page),
            nextCursor=page[-1][0].slug if len(rows) > limit else None,
        )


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
