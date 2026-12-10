from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import and_, case, exists, func, literal, or_, select
from sqlalchemy.orm import Session

from app.api.exams import public_cycle_conditions, public_track_conditions
from app.api.quizzes import (
    AttemptResponse,
    QuizResponse,
    active_user,
    public_question_condition,
    quiz_response,
    result_for,
)
from app.api.syllabuses import current_syllabus, leaf_ids
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import (
    ExamAuthority,
    ExamCycle,
    ExamTrack,
    QuestionExamMap,
    QuestionTopic,
    QuestionVersion,
    Quiz,
    QuizAttempt,
    QuizBookmark,
    QuizComment,
    QuizLike,
    SyllabusNode,
    SyllabusVersion,
    Topic,
    User,
    UserExamGoal,
    UserFollow,
    UserTopic,
)
from app.safety import block_relationship

router = APIRouter(tags=["feed"])


class FeedTopic(BaseModel):
    slug: str
    name: str


class FeedExam(BaseModel):
    cycleId: UUID
    title: str


class FeedItem(BaseModel):
    quiz: QuizResponse
    attempt: Optional[AttemptResponse]
    likeCount: int
    likedByMe: bool
    bookmarkedByMe: bool
    commentCount: int
    topics: list[FeedTopic]
    exams: list[FeedExam]


class FeedResponse(BaseModel):
    items: list[FeedItem]
    nextCursor: Optional[str]
    syllabusVersionId: Optional[UUID] = None


def optional_firebase_user(
    authorization: Optional[str] = Header(default=None),
) -> Optional[dict]:
    if authorization is None:
        return None
    return require_firebase_user(authorization)


@router.get("/feed", response_model=FeedResponse)
def get_feed(
    response: Response,
    mode: Literal["all", "unattempted", "completed", "incorrect"] = "all",
    scope: Literal["all", "following"] = "all",
    examCycleId: Optional[UUID] = None,
    nodeId: Optional[UUID] = None,
    quizId: Optional[UUID] = None,
    topic: Optional[str] = Query(default=None, min_length=1, max_length=120),
    limit: int = Query(default=20, ge=1, le=50),
    cursor: Optional[str] = None,
    firebase_user: Optional[dict] = Depends(optional_firebase_user),
) -> FeedResponse:
    response.headers["Cache-Control"] = "private, no-store"
    if firebase_user is None and (mode != "all" or scope == "following"):
        raise HTTPException(status_code=401, detail="sign in to filter attempts")
    if nodeId is not None and examCycleId is None:
        raise HTTPException(status_code=422, detail="a topic filter requires an exam cycle")

    cursor_phase = cursor_id = cursor_version = cursor_node = cursor_topic = None
    if cursor:
        try:
            parts = cursor.split(":")
            if scope == "following":
                if not parts or parts.pop() != "following":
                    raise ValueError("invalid cursor scope")
            if topic is not None:
                if not parts:
                    raise ValueError("missing cursor topic")
                cursor_topic = UUID(parts.pop())
            if len(parts) != (4 if examCycleId else 2):
                raise ValueError("invalid cursor fields")
            phase, raw_id = parts[:2]
            if phase not in ("0", "1"):
                raise ValueError("invalid cursor phase")
            cursor_phase, cursor_id = int(phase), UUID(raw_id)
            if examCycleId:
                cursor_version = UUID(parts[2])
                cursor_node = UUID(parts[3]) if parts[3] != "-" else None
        except ValueError as error:
            raise HTTPException(status_code=400, detail="invalid cursor") from error

    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user) if firebase_user is not None else None
        selected_topic = None
        if topic is not None:
            selected_topic = session.scalar(select(Topic).where(
                Topic.slug == topic, Topic.active.is_(True)
            ))
            if selected_topic is None:
                raise HTTPException(status_code=404, detail="topic not found")
            if cursor and cursor_topic != selected_topic.id:
                raise HTTPException(status_code=409, detail="topic selection changed")
        version = None
        rank_conditions = []
        if selected_topic is not None:
            rank_conditions.append(exists(select(QuestionTopic.topic_id).where(
                QuestionTopic.question_version_id == QuestionVersion.id,
                QuestionTopic.topic_id == selected_topic.id,
            )))
        if examCycleId is not None:
            version, nodes = current_syllabus(session, examCycleId)
            if cursor and (cursor_version != version.id or cursor_node != nodeId):
                raise HTTPException(status_code=409, detail="exam feed selection changed")
            selected_leaves = leaf_ids(nodes, nodeId)
            mapped = exists(select(QuestionExamMap.id).where(
                QuestionExamMap.question_version_id == QuestionVersion.id,
                QuestionExamMap.node_id.in_(selected_leaves),
                QuestionExamMap.review_state == "APPROVED",
            ))
            rank_conditions.extend([
                Quiz.lifecycle == "PUBLISHED",
                QuestionVersion.status == "APPROVED",
                QuestionVersion.reviewed_by.is_not(None),
                QuestionVersion.approved_at.is_not(None),
                mapped,
            ])
        if scope == "following":
            if user is None:
                raise HTTPException(status_code=401, detail="sign in to view your following feed")
            followed_topic = exists(select(QuestionTopic.topic_id).join(
                UserTopic, UserTopic.topic_id == QuestionTopic.topic_id
            ).join(Topic, Topic.id == QuestionTopic.topic_id).where(
                QuestionTopic.question_version_id == QuestionVersion.id,
                UserTopic.user_id == user.id,
                Topic.active.is_(True),
            ))
            followed_creator = exists(
                select(UserFollow.follower_id)
                .join(User, User.id == UserFollow.followed_id)
                .where(
                    UserFollow.follower_id == user.id,
                    UserFollow.followed_id == Quiz.author_id,
                    User.state == "ACTIVE",
                )
            )
            followed_exam = exists(
                select(QuestionExamMap.id)
                .join(SyllabusNode, SyllabusNode.id == QuestionExamMap.node_id)
                .join(SyllabusVersion, SyllabusVersion.id == SyllabusNode.version_id)
                .join(ExamCycle, ExamCycle.id == SyllabusVersion.cycle_id)
                .join(ExamTrack, ExamTrack.id == ExamCycle.track_id)
                .join(ExamAuthority, ExamAuthority.id == ExamTrack.authority_id)
                .join(UserExamGoal, UserExamGoal.cycle_id == ExamCycle.id)
                .where(
                    QuestionExamMap.question_version_id == QuestionVersion.id,
                    QuestionExamMap.review_state == "APPROVED",
                    SyllabusVersion.is_current.is_(True),
                    SyllabusVersion.review_state == "APPROVED",
                    UserExamGoal.user_id == user.id,
                    UserExamGoal.active.is_(True),
                    QuestionVersion.status == "APPROVED",
                    QuestionVersion.reviewed_by.is_not(None),
                    QuestionVersion.approved_at.is_not(None),
                    Quiz.lifecycle == "PUBLISHED",
                    *public_track_conditions(),
                    *public_cycle_conditions(),
                )
            )
            rank_conditions.append(or_(followed_topic, followed_creator, followed_exam))
        if rank_conditions:
            ranked = (
                select(
                    Quiz.id.label("quiz_id"),
                    func.row_number().over(
                        partition_by=QuestionVersion.question_id,
                        order_by=(QuestionVersion.version_number.desc(), Quiz.id),
                    ).label("rank"),
                )
                .join(QuestionVersion, Quiz.question_version_id == QuestionVersion.id)
                .where(public_question_condition(), *rank_conditions).subquery()
            )
        join_condition = and_(
            QuizAttempt.question_version_id == QuestionVersion.id,
            QuizAttempt.user_id == user.id if user is not None else False,
            QuizAttempt.status == "GRADED",
        )
        phase = case((QuizAttempt.id.is_(None), 0), else_=1)
        like_count = select(func.count()).select_from(QuizLike).where(
            QuizLike.quiz_id == Quiz.id
        ).correlate(Quiz).scalar_subquery()
        liked_by_user = (
            exists(select(QuizLike.user_id).where(
                QuizLike.quiz_id == Quiz.id, QuizLike.user_id == user.id,
            ))
            if user is not None else literal(False)
        )
        bookmarked_by_user = (
            exists(select(QuizBookmark.id).where(
                QuizBookmark.quiz_id == Quiz.id, QuizBookmark.user_id == user.id,
            ))
            if user is not None else literal(False)
        )
        comment_count = select(func.count()).select_from(QuizComment).where(
            QuizComment.quiz_id == Quiz.id,
            QuizComment.status == "VISIBLE",
        ).correlate(Quiz).scalar_subquery()
        query = (
            select(
                Quiz, QuestionVersion, QuizAttempt, phase, like_count, liked_by_user,
                bookmarked_by_user, comment_count,
            )
            .join(QuestionVersion, Quiz.question_version_id == QuestionVersion.id)
            .outerjoin(QuizAttempt, join_condition)
            .where(public_question_condition())
        )
        if quizId is not None:
            query = query.where(Quiz.id == quizId)
        if user is not None:
            query = query.where(~block_relationship(user.id, Quiz.author_id))
        if rank_conditions:
            query = query.where(Quiz.id.in_(
                select(ranked.c.quiz_id).where(ranked.c.rank == 1)
            ))
        if mode == "unattempted":
            query = query.where(QuizAttempt.id.is_(None))
        elif mode == "completed":
            query = query.where(QuizAttempt.id.is_not(None))
        elif mode == "incorrect":
            query = query.where(QuizAttempt.is_correct.is_(False))
        if cursor_id is not None:
            query = query.where(or_(
                phase > cursor_phase,
                and_(phase == cursor_phase, Quiz.id > cursor_id),
            ))
        rows = session.execute(query.order_by(phase, Quiz.id).limit(limit + 1)).all()
        page = rows[:limit]
        version_ids = [question.id for _, question, *_ in page]
        topics_by_version: dict[UUID, list[FeedTopic]] = {}
        for version_id, topic_slug, topic_name in session.execute(
            select(QuestionTopic.question_version_id, Topic.slug, Topic.name)
            .join(Topic, Topic.id == QuestionTopic.topic_id)
            .where(QuestionTopic.question_version_id.in_(version_ids), Topic.active.is_(True))
            .order_by(Topic.name, Topic.id)
        ):
            topics_by_version.setdefault(version_id, []).append(
                FeedTopic(slug=topic_slug, name=topic_name)
            )
        exams_by_version: dict[UUID, list[FeedExam]] = {}
        for version_id, cycle_id, track_title, cycle_title in session.execute(
            select(
                QuestionExamMap.question_version_id, ExamCycle.id, ExamTrack.title, ExamCycle.title,
            )
            .join(QuestionVersion, QuestionVersion.id == QuestionExamMap.question_version_id)
            .join(SyllabusNode, SyllabusNode.id == QuestionExamMap.node_id)
            .join(SyllabusVersion, SyllabusVersion.id == SyllabusNode.version_id)
            .join(ExamCycle, ExamCycle.id == SyllabusVersion.cycle_id)
            .join(ExamTrack, ExamTrack.id == ExamCycle.track_id)
            .join(ExamAuthority, ExamAuthority.id == ExamTrack.authority_id)
            .where(
                QuestionExamMap.question_version_id.in_(version_ids),
                QuestionExamMap.review_state == "APPROVED",
                QuestionVersion.status == "APPROVED",
                QuestionVersion.reviewed_by.is_not(None),
                QuestionVersion.approved_at.is_not(None),
                SyllabusVersion.is_current.is_(True),
                SyllabusVersion.review_state == "APPROVED",
                *public_track_conditions(), *public_cycle_conditions(),
            ).distinct().order_by(ExamTrack.title, ExamCycle.title, ExamCycle.id)
        ):
            exams_by_version.setdefault(version_id, []).append(
                FeedExam(cycleId=cycle_id, title=f"{track_title} - {cycle_title}")
            )
        items = [
            FeedItem(
                quiz=quiz_response(quiz, question),
                attempt=result_for(attempt, question, False) if attempt is not None else None,
                likeCount=like_count,
                likedByMe=liked_by_user,
                bookmarkedByMe=bookmarked_by_user,
                commentCount=comment_count,
                topics=topics_by_version.get(question.id, []),
                exams=exams_by_version.get(question.id, []),
            )
            for (
                quiz, question, attempt, _, like_count, liked_by_user,
                bookmarked_by_user, comment_count,
            ) in page
        ]
        next_cursor = f"{page[-1][3]}:{page[-1][0].id}" if len(rows) > limit else None
        if next_cursor and version is not None:
            next_cursor += f":{version.id}:{nodeId or '-'}"
        if next_cursor and selected_topic is not None:
            next_cursor += f":{selected_topic.id}"
        if next_cursor and scope == "following":
            next_cursor += ":following"
        return FeedResponse(
            items=items, nextCursor=next_cursor,
            syllabusVersionId=version.id if version is not None else None,
        )
