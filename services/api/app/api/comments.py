import hashlib
import json
from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.quizzes import active_user, published_question
from app.community_guidelines import GUIDELINES_VERSION
from app.config import settings
from app.database import get_engine
from app.firebase_auth import require_firebase_user
from app.models import (
    ContentReport,
    QuizAttempt,
    QuizComment,
    QuizCommentEdit,
    User,
    UserBlock,
)
from app.safety import block_relationship, ensure_users_not_blocked

router = APIRouter(tags=["comments and safety"])

COMMENT_LIMIT = 10
COMMENT_WINDOW = timedelta(minutes=10)
COMMENT_EDIT_LIMIT = 10
COMMENT_EDIT_WINDOW = timedelta(minutes=10)
REPORT_LIMIT = 10
REPORT_WINDOW = timedelta(hours=1)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=1000)
    parentId: Optional[int] = None
    idempotencyKey: Optional[UUID] = None


class CommentEditRequest(BaseModel):
    body: str = Field(min_length=1, max_length=1000)
    expectedRevision: Optional[int] = Field(default=None, ge=0)


class CommentResponse(BaseModel):
    id: int
    quizId: UUID
    authorId: UUID
    authorLabel: str
    parentId: Optional[int]
    body: Optional[str]
    status: str
    editRevision: int


class CommentListResponse(BaseModel):
    items: list[CommentResponse]
    nextCursor: Optional[str]


class CommentCountResponse(BaseModel):
    count: int


class ReportCreate(BaseModel):
    targetType: Literal["QUIZ", "COMMENT", "USER"]
    targetId: str = Field(min_length=1, max_length=64)
    reason: Literal["ABUSE", "SPAM", "PRIVACY", "MISLEADING", "OTHER"]
    details: Optional[str] = Field(default=None, max_length=1000)


class ReportResponse(BaseModel):
    id: UUID
    targetType: str
    targetId: str
    reason: str
    details: Optional[str]
    status: str
    targetBody: Optional[str]


class CommentRemovalRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=240)


class ReportReceipt(BaseModel):
    id: UUID
    status: str


def require_comment_access(session: Session, user_id: UUID, quiz_id: UUID) -> None:
    quiz, question = published_question(session, quiz_id)
    ensure_users_not_blocked(session, user_id, quiz.author_id)
    has_attempt = session.scalar(select(exists().where(
        QuizAttempt.user_id == user_id,
        QuizAttempt.question_version_id == question.id,
        QuizAttempt.status == "GRADED",
    )))
    if not has_attempt:
        raise HTTPException(status_code=403, detail="attempt the quiz to unlock comments")


def require_guidelines_accepted(user: User) -> None:
    if user.community_guidelines_version != GUIDELINES_VERSION:
        raise HTTPException(
            status_code=403, detail="accept the current community guidelines to comment"
        )


def lock_active_user(session: Session, user_id: UUID) -> None:
    # Serialize quota checks and inserts per account; SQLite ignores FOR UPDATE.
    if session.get_bind().dialect.name == "sqlite":
        result = session.execute(
            update(User).where(User.id == user_id, User.state == "ACTIVE").values(state=User.state)
        )
        active = result.rowcount == 1
    else:
        active = session.scalar(
            select(User.id).where(User.id == user_id, User.state == "ACTIVE").with_for_update()
        ) is not None
    if not active:
        raise HTTPException(status_code=403, detail="account is not active")


def rate_limit_time(session: Session) -> datetime:
    clock = (
        func.clock_timestamp()
        if session.get_bind().dialect.name == "postgresql"
        else func.current_timestamp()
    )
    now = session.scalar(select(clock))
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now


def enforce_write_limit(
    session: Session, user_id: UUID, kind: Literal["comments", "comment edits", "reports"],
    now: datetime,
) -> None:
    if kind == "comment edits":
        limit, window = COMMENT_EDIT_LIMIT, COMMENT_EDIT_WINDOW
        query = (
            select(QuizCommentEdit.created_at)
            .join(QuizComment, QuizComment.id == QuizCommentEdit.comment_id)
            .where(
                QuizComment.author_id == user_id, QuizCommentEdit.editor_id == user_id,
                QuizCommentEdit.created_at > now - window,
            )
            .order_by(QuizCommentEdit.created_at)
        )
    else:
        model = QuizComment if kind == "comments" else ContentReport
        owner = QuizComment.author_id if kind == "comments" else ContentReport.reporter_id
        limit, window = (
            (COMMENT_LIMIT, COMMENT_WINDOW) if kind == "comments" else (REPORT_LIMIT, REPORT_WINDOW)
        )
        query = (
            select(model.created_at)
            .where(owner == user_id, model.created_at > now - window)
            .order_by(model.created_at)
        )
    created = session.scalars(query.limit(limit)).all()
    if len(created) >= limit:
        oldest = created[0]
        if oldest.tzinfo is None:
            oldest = oldest.replace(tzinfo=timezone.utc)
        retry_after = max(1, ceil((oldest + window - now).total_seconds()))
        raise HTTPException(
            status_code=429,
            detail=f"Too many {kind}. Please try again later.",
            headers={"Retry-After": str(retry_after), "Cache-Control": "private, no-store"},
        )


def comment_response(comment: QuizComment) -> CommentResponse:
    return CommentResponse(
        id=comment.id,
        quizId=comment.quiz_id,
        authorId=comment.author_id,
        authorLabel=f"Learner-{comment.author_id.hex[:6]}",
        parentId=comment.parent_id,
        body=comment.body if comment.status == "VISIBLE" else None,
        status=comment.status,
        editRevision=comment.edit_revision,
    )


def moderator_user(session: Session, firebase_user: dict) -> User:
    user = active_user(session, firebase_user)
    allowed_uids = {
        uid.strip() for uid in settings.moderator_firebase_uids.split(",") if uid.strip()
    }
    if firebase_user["uid"] not in allowed_uids:
        raise HTTPException(status_code=403, detail="moderator access required")
    return user


def parse_positive_cursor(cursor: Optional[str]) -> Optional[int]:
    if cursor is None:
        return None
    try:
        parsed = int(cursor)
        if parsed < 1:
            raise ValueError("cursor must be positive")
        return parsed
    except ValueError as error:
        raise HTTPException(status_code=400, detail="invalid cursor") from error


@router.get("/quizzes/{quiz_id}/comments/count", response_model=CommentCountResponse)
def comment_count(quiz_id: UUID) -> CommentCountResponse:
    with Session(get_engine(settings.database_url)) as session:
        published_question(session, quiz_id)
        count = session.scalar(select(func.count()).select_from(QuizComment).where(
            QuizComment.quiz_id == quiz_id,
            QuizComment.status == "VISIBLE",
        ))
        return CommentCountResponse(count=count or 0)


@router.get("/quizzes/{quiz_id}/comments", response_model=CommentListResponse)
def list_comments(
    quiz_id: UUID,
    response: Response,
    limit: int = Query(default=20, ge=1, le=50),
    cursor: Optional[str] = None,
    firebase_user: dict = Depends(require_firebase_user),
) -> CommentListResponse:
    response.headers["Cache-Control"] = "private, no-store"
    cursor_id = parse_positive_cursor(cursor)
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        require_comment_access(session, user.id, quiz_id)
        query = select(QuizComment).where(
            QuizComment.quiz_id == quiz_id,
            QuizComment.status.in_(("VISIBLE", "DELETED", "REMOVED")),
            ~block_relationship(user.id, QuizComment.author_id),
        )
        if cursor_id is not None:
            query = query.where(QuizComment.id > cursor_id)
        rows = session.scalars(
            query.order_by(QuizComment.id).limit(limit + 1)
        ).all()
        page = rows[:limit]
        next_cursor = str(page[-1].id) if len(rows) > limit else None
        return CommentListResponse(
            items=[comment_response(comment) for comment in page],
            nextCursor=next_cursor,
        )


@router.post(
    "/quizzes/{quiz_id}/comments", response_model=CommentResponse, status_code=201,
    responses={
        200: {"model": CommentResponse, "description": "Existing comment returned on retry"},
        409: {"description": "Idempotency key already used for a different or unavailable comment"},
        429: {
            "description": "Comment creation limit reached",
            "headers": {"Retry-After": {"schema": {"type": "integer"}, "description": "Seconds"}},
        },
    },
)
def create_comment(
    quiz_id: UUID,
    request: CommentCreate,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CommentResponse:
    response.headers["Cache-Control"] = "private, no-store"
    body = request.body.strip()
    if not body:
        raise HTTPException(status_code=422, detail="comment cannot be blank")
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        require_comment_access(session, user.id, quiz_id)
        require_guidelines_accepted(user)
        lock_active_user(session, user.id)
        request_hash = None
        if request.idempotencyKey is not None:
            encoded = json.dumps(
                [str(request.idempotencyKey), str(quiz_id), request.parentId, body],
                ensure_ascii=False, separators=(",", ":"),
            ).encode("utf-8")
            request_hash = hashlib.sha256(encoded).hexdigest()
            existing = session.scalar(select(QuizComment).where(
                QuizComment.author_id == user.id,
                QuizComment.idempotency_key == request.idempotencyKey,
            ))
            if existing is not None:
                if existing.request_hash != request_hash or existing.status != "VISIBLE":
                    raise HTTPException(
                        status_code=409, detail="idempotency key already used",
                        headers={"Cache-Control": "private, no-store"},
                    )
                if request.parentId is not None:
                    parent = session.get(QuizComment, request.parentId)
                    if parent is not None:
                        ensure_users_not_blocked(session, user.id, parent.author_id)
                response.status_code = 200
                return comment_response(existing)
        if request.parentId is not None:
            parent = session.get(QuizComment, request.parentId)
            if (
                parent is None or parent.quiz_id != quiz_id or parent.status != "VISIBLE"
            ):
                raise HTTPException(status_code=404, detail="comment not found")
            if parent.parent_id is not None:
                raise HTTPException(status_code=422, detail="replies cannot have replies")
            ensure_users_not_blocked(session, user.id, parent.author_id)
        now = rate_limit_time(session)
        enforce_write_limit(session, user.id, "comments", now)
        comment = QuizComment(
            quiz_id=quiz_id,
            author_id=user.id,
            parent_id=request.parentId,
            idempotency_key=request.idempotencyKey,
            request_hash=request_hash,
            body=body,
            status="VISIBLE",
            created_at=now,
        )
        session.add(comment)
        session.commit()
        session.refresh(comment)
        return comment_response(comment)


@router.patch(
    "/comments/{comment_id}", response_model=CommentResponse,
    responses={
        409: {"description": "Comment changed since the requested revision"},
        429: {
            "description": "Comment edit limit reached",
            "headers": {"Retry-After": {"schema": {"type": "integer"}, "description": "Seconds"}},
        },
    },
)
def edit_comment(
    comment_id: int,
    request: CommentEditRequest,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> CommentResponse:
    response.headers["Cache-Control"] = "private, no-store"
    body = request.body.strip()
    if not body:
        raise HTTPException(status_code=422, detail="comment cannot be blank")
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        comment = session.get(QuizComment, comment_id)
        if comment is None or comment.status != "VISIBLE":
            raise HTTPException(status_code=404, detail="comment not found")
        if comment.author_id != user.id:
            raise HTTPException(status_code=403, detail="only the author can edit this comment")
        require_comment_access(session, user.id, comment.quiz_id)
        require_guidelines_accepted(user)
        lock_active_user(session, user.id)
        comment = session.scalar(
            select(QuizComment).where(QuizComment.id == comment_id).with_for_update()
            .execution_options(populate_existing=True)
        )
        if comment is None or comment.status != "VISIBLE":
            raise HTTPException(status_code=404, detail="comment not found")
        if comment.author_id != user.id:
            raise HTTPException(status_code=403, detail="only the author can edit this comment")
        if (
            request.expectedRevision is not None
            and request.expectedRevision != comment.edit_revision
        ):
            if request.expectedRevision + 1 == comment.edit_revision and comment.body == body:
                return comment_response(comment)
            raise HTTPException(
                status_code=409, detail="Comment changed since you started editing.",
                headers={"Cache-Control": "private, no-store"},
            )
        if comment.body == body:
            return comment_response(comment)
        now = rate_limit_time(session)
        enforce_write_limit(session, user.id, "comment edits", now)
        session.add(QuizCommentEdit(
            comment_id=comment.id, editor_id=user.id, previous_body=comment.body, created_at=now,
        ))
        comment.body = body
        comment.edit_revision += 1
        comment.updated_at = now
        session.commit()
        session.refresh(comment)
        return comment_response(comment)


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(
    comment_id: int,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> Response:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        comment = session.get(QuizComment, comment_id)
        if comment is None or comment.status != "VISIBLE":
            raise HTTPException(status_code=404, detail="comment not found")
        if comment.author_id != user.id:
            raise HTTPException(status_code=403, detail="only the author can delete this comment")
        require_comment_access(session, user.id, comment.quiz_id)
        comment.body = ""
        comment.status = "DELETED"
        comment.request_hash = None
        comment.updated_at = datetime.now(timezone.utc)
        session.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


@router.get("/me/blocks", response_model=list[UUID])
def list_blocks(
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> list[UUID]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        return list(session.scalars(select(UserBlock.blocked_user_id).where(
            UserBlock.blocker_id == user.id
        )).all())


@router.put("/users/{blocked_user_id}/block", status_code=204)
def block_user(
    blocked_user_id: UUID,
    firebase_user: dict = Depends(require_firebase_user),
) -> Response:
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        if blocked_user_id == user.id:
            raise HTTPException(status_code=400, detail="cannot block yourself")
        target = session.get(User, blocked_user_id)
        if target is None or target.state != "ACTIVE":
            raise HTTPException(status_code=404, detail="user not found")
        if session.get(UserBlock, (user.id, blocked_user_id)) is None:
            session.add(UserBlock(blocker_id=user.id, blocked_user_id=blocked_user_id))
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                if session.get(UserBlock, (user.id, blocked_user_id)) is None:
                    raise
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


@router.delete("/users/{blocked_user_id}/block", status_code=204)
def unblock_user(
    blocked_user_id: UUID,
    firebase_user: dict = Depends(require_firebase_user),
) -> Response:
    with Session(get_engine(settings.database_url)) as session:
        user = active_user(session, firebase_user)
        session.execute(delete(UserBlock).where(
            UserBlock.blocker_id == user.id,
            UserBlock.blocked_user_id == blocked_user_id,
        ))
        session.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


@router.post(
    "/reports", response_model=ReportReceipt, status_code=201,
    responses={429: {
        "description": "Report creation limit reached",
        "headers": {"Retry-After": {"schema": {"type": "integer"}, "description": "Seconds"}},
    }},
)
def report_content(
    request: ReportCreate,
    response: Response,
    firebase_user: dict = Depends(require_firebase_user),
) -> ReportReceipt:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        reporter = active_user(session, firebase_user)
        target_snapshot: Optional[str] = None
        if request.targetType == "QUIZ":
            try:
                target_id = UUID(request.targetId)
            except ValueError as error:
                raise HTTPException(status_code=404, detail="quiz not found") from error
            published_question(session, target_id)
            normalized_target_id = str(target_id)
        elif request.targetType == "COMMENT":
            try:
                comment_id = int(request.targetId)
            except ValueError as error:
                raise HTTPException(status_code=404, detail="comment not found") from error
            comment = session.get(QuizComment, comment_id)
            if comment is None or comment.status != "VISIBLE":
                raise HTTPException(status_code=404, detail="comment not found")
            published_question(session, comment.quiz_id)
            normalized_target_id = str(comment_id)
            target_snapshot = comment.body
        else:
            try:
                target_id = UUID(request.targetId)
            except ValueError as error:
                raise HTTPException(status_code=404, detail="user not found") from error
            target = session.get(User, target_id)
            if target is None or target.state != "ACTIVE" or target.id == reporter.id:
                raise HTTPException(status_code=404, detail="user not found")
            normalized_target_id = str(target_id)

        lock_active_user(session, reporter.id)
        report = session.scalar(select(ContentReport).where(
            ContentReport.reporter_id == reporter.id,
            ContentReport.target_type == request.targetType,
            ContentReport.target_id == normalized_target_id,
        ))
        if report is None:
            now = rate_limit_time(session)
            enforce_write_limit(session, reporter.id, "reports", now)
            report = ContentReport(
                reporter_id=reporter.id,
                target_type=request.targetType,
                target_id=normalized_target_id,
                target_snapshot=target_snapshot,
                reason=request.reason,
                details=request.details.strip() if request.details else None,
                status="OPEN",
                created_at=now,
            )
            session.add(report)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                report = session.scalar(select(ContentReport).where(
                    ContentReport.reporter_id == reporter.id,
                    ContentReport.target_type == request.targetType,
                    ContentReport.target_id == normalized_target_id,
                ))
                if report is None:
                    raise
        session.refresh(report)
        return ReportReceipt(id=report.id, status=report.status)


@router.get("/admin/reports", response_model=list[ReportResponse])
def list_reports(
    response: Response,
    limit: int = Query(default=20, ge=1, le=50),
    firebase_user: dict = Depends(require_firebase_user),
) -> list[ReportResponse]:
    response.headers["Cache-Control"] = "private, no-store"
    with Session(get_engine(settings.database_url)) as session:
        moderator_user(session, firebase_user)
        reports = session.scalars(select(ContentReport).where(
            ContentReport.status == "OPEN"
        ).order_by(ContentReport.created_at, ContentReport.id).limit(limit)).all()
        results = []
        for report in reports:
            results.append(ReportResponse(
                id=report.id,
                targetType=report.target_type,
                targetId=report.target_id,
                reason=report.reason,
                details=report.details,
                status=report.status,
                targetBody=report.target_snapshot,
            ))
        return results


@router.post("/admin/comments/{comment_id}/remove", status_code=204)
def moderate_remove_comment(
    comment_id: int,
    request: CommentRemovalRequest,
    firebase_user: dict = Depends(require_firebase_user),
) -> Response:
    reason = request.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="removal reason cannot be blank")
    with Session(get_engine(settings.database_url)) as session:
        moderator = moderator_user(session, firebase_user)
        comment = session.get(QuizComment, comment_id)
        if comment is None:
            raise HTTPException(status_code=404, detail="comment not found")
        if comment.status == "VISIBLE":
            comment.status = "REMOVED"
            comment.request_hash = None
            comment.removal_reason = reason
            comment.removed_by_id = moderator.id
            comment.updated_at = datetime.now(timezone.utc)
            session.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


@router.post("/admin/reports/{report_id}/resolve", status_code=204)
def resolve_report(
    report_id: UUID,
    firebase_user: dict = Depends(require_firebase_user),
) -> Response:
    with Session(get_engine(settings.database_url)) as session:
        moderator = moderator_user(session, firebase_user)
        report = session.get(ContentReport, report_id)
        if report is None:
            raise HTTPException(status_code=404, detail="report not found")
        if report.status == "OPEN":
            report.status = "RESOLVED"
            report.resolved_by_id = moderator.id
            report.resolved_at = datetime.now(timezone.utc)
            session.commit()
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})
