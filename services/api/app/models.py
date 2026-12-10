import uuid
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import (
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

json_type = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    firebase_uid: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    handle_normalized: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    terms_version: Mapped[Optional[str]] = mapped_column(String(32))
    community_guidelines_version: Mapped[Optional[str]] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class UserTopic(Base):
    __tablename__ = "user_topics"
    __table_args__ = (
        UniqueConstraint("user_id", "topic_id", name="uq_user_topic"),
        Index("ix_user_topics_topic_user", "topic_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("topics.id", ondelete="RESTRICT"), primary_key=True
    )


class UserFollow(Base):
    __tablename__ = "user_follows"
    __table_args__ = (
        CheckConstraint("follower_id != followed_id", name="ck_user_follow_not_self"),
        Index("ix_user_follows_followed_follower", "followed_id", "follower_id"),
    )

    follower_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    followed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class QuestionTopic(Base):
    __tablename__ = "question_topics"
    __table_args__ = (Index("ix_question_topics_topic_version", "topic_id", "question_version_id"),)

    question_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("question_versions.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("topics.id", ondelete="RESTRICT"), primary_key=True
    )


class Quiz(Base):
    __tablename__ = "quizzes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    author_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    lifecycle: Mapped[str] = mapped_column(String(24), nullable=False, default="PUBLISHED")
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="PUBLIC")
    question_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("question_versions.id", ondelete="RESTRICT")
    )
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ExamPracticeSeries(Base):
    __tablename__ = "exam_practice_series"
    __table_args__ = (
        Index("ix_exam_practice_series_cycle_id", "cycle_id", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exam_cycles.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    published_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ExamPracticeSeriesItem(Base):
    __tablename__ = "exam_practice_series_items"
    __table_args__ = (
        UniqueConstraint("series_id", "quiz_id", name="uq_practice_series_quiz"),
        CheckConstraint("position >= 0", name="ck_practice_series_position"),
    )

    series_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exam_practice_series.id", ondelete="CASCADE"),
        primary_key=True,
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("quizzes.id", ondelete="RESTRICT"), nullable=False
    )
    question_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("question_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )


class TimedMock(Base):
    __tablename__ = "timed_mocks"
    __table_args__ = (
        CheckConstraint("duration_seconds BETWEEN 60 AND 14400", name="ck_mock_duration"),
        CheckConstraint(
            "correct_points > 0 AND incorrect_penalty >= 0",
            name="ck_mock_points",
        ),
        Index("ix_timed_mocks_cycle_id", "cycle_id", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exam_cycles.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    correct_points: Mapped[int] = mapped_column(Integer, nullable=False)
    incorrect_penalty: Mapped[int] = mapped_column(Integer, nullable=False)
    questions: Mapped[list[dict[str, Any]]] = mapped_column(json_type, nullable=False)
    published_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TimedMockAttempt(Base):
    __tablename__ = "timed_mock_attempts"
    __table_args__ = (
        UniqueConstraint("mock_id", "user_id", name="uq_mock_attempt_user"),
        CheckConstraint("revision >= 0", name="ck_mock_attempt_revision"),
        CheckConstraint(
            "(submitted_at IS NULL AND score IS NULL) OR "
            "(submitted_at IS NOT NULL AND score IS NOT NULL)",
            name="ck_mock_attempt_result",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mock_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("timed_mocks.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    answers: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score: Mapped[Optional[int]] = mapped_column(Integer)


class QuizLike(Base):
    __tablename__ = "quiz_likes"
    __table_args__ = (Index("ix_quiz_likes_quiz_id", "quiz_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("quizzes.id", ondelete="CASCADE"), primary_key=True
    )


class QuizBookmark(Base):
    __tablename__ = "quiz_bookmarks"
    __table_args__ = (
        UniqueConstraint("user_id", "quiz_id", name="uq_quiz_bookmark_user_quiz"),
        Index("ix_quiz_bookmarks_user_id_id", "user_id", "id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False
    )


class QuizComment(Base):
    __tablename__ = "quiz_comments"
    __table_args__ = (
        CheckConstraint("length(body) <= 1000", name="ck_quiz_comment_body_length"),
        CheckConstraint(
            "status IN ('VISIBLE', 'DELETED', 'REMOVED')", name="ck_quiz_comment_status"
        ),
        Index("ix_quiz_comments_quiz_id_id", "quiz_id", "id"),
        Index("ix_quiz_comments_author_id_id", "author_id", "id"),
        Index("uq_quiz_comments_author_request", "author_id", "idempotency_key", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    parent_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("quiz_comments.id", ondelete="SET NULL")
    )
    idempotency_key: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True))
    request_hash: Mapped[Optional[str]] = mapped_column(String(64))
    edit_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="VISIBLE")
    removal_reason: Mapped[Optional[str]] = mapped_column(String(240))
    removed_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class QuizCommentEdit(Base):
    __tablename__ = "quiz_comment_edits"
    __table_args__ = (Index("ix_quiz_comment_edits_comment_id_id", "comment_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    comment_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("quiz_comments.id", ondelete="CASCADE"), nullable=False
    )
    editor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    previous_body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ContentReport(Base):
    __tablename__ = "content_reports"
    __table_args__ = (
        UniqueConstraint(
            "reporter_id", "target_type", "target_id", name="uq_reporter_target"
        ),
        CheckConstraint(
            "target_type IN ('QUIZ', 'COMMENT', 'USER')", name="ck_report_target_type"
        ),
        CheckConstraint(
            "status IN ('OPEN', 'RESOLVED')", name="ck_report_status"
        ),
        Index("ix_content_reports_status_created", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    reporter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_snapshot: Mapped[Optional[str]] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    resolved_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class UserBlock(Base):
    __tablename__ = "user_blocks"
    __table_args__ = (
        CheckConstraint("blocker_id != blocked_user_id", name="ck_user_block_not_self"),
        Index("ix_user_blocks_blocked_blocker", "blocked_user_id", "blocker_id"),
    )

    blocker_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    blocked_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_attempt_idempotency"),
        UniqueConstraint("user_id", "question_version_id", name="uq_first_question_attempt"),
        Index("ix_quiz_attempts_user_quiz", "user_id", "quiz_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False
    )
    question_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("question_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="GRADED")
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    response: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    versions: Mapped[list["QuestionVersion"]] = relationship(
        back_populates="question", cascade="all, delete-orphan"
    )


class QuestionVersion(Base):
    __tablename__ = "question_versions"
    __table_args__ = (
        UniqueConstraint("question_id", "version_number", name="uq_question_version_number"),
        Index("ix_question_versions_question_status", "question_id", "status"),
        Index("ix_question_versions_status_submitted_at", "status", "submitted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    question_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("questions.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    question_type: Mapped[str] = mapped_column(String(32), nullable=False)
    language: Mapped[str] = mapped_column(String(16), nullable=False)
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[list[dict[str, Any]]] = mapped_column(json_type, nullable=False)
    difficulty: Mapped[Optional[str]] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    explanation: Mapped[Optional[str]] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    supersedes_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("question_versions.id")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    rights_attested_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    rights_statement: Mapped[Optional[str]] = mapped_column(Text)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[Optional[str]] = mapped_column(Text)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )

    question: Mapped[Question] = relationship(back_populates="versions")
    answer_key: Mapped[Optional["QuestionAnswerKey"]] = relationship(
        back_populates="question_version", cascade="all, delete-orphan", uselist=False
    )
    references: Mapped[list["QuestionReference"]] = relationship(
        back_populates="question_version", cascade="all, delete-orphan"
    )


class QuestionAnswerKey(Base):
    __tablename__ = "question_answer_keys"

    question_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("question_versions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    answer_data: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)

    question_version: Mapped[QuestionVersion] = relationship(back_populates="answer_key")


class QuestionReference(Base):
    __tablename__ = "question_references"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    question_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("question_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    accessed_on: Mapped[Optional[date]] = mapped_column(Date)

    question_version: Mapped[QuestionVersion] = relationship(back_populates="references")


class ExamAuthority(Base):
    __tablename__ = "exam_authorities"
    __table_args__ = (
        CheckConstraint("official_url LIKE 'https://%'", name="ck_exam_authority_https"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    official_url: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ExamTrack(Base):
    __tablename__ = "exam_tracks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    authority_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exam_authorities.id", ondelete="RESTRICT"), nullable=False
    )
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(json_type, nullable=False, default=list)
    languages: Mapped[list[str]] = mapped_column(json_type, nullable=False, default=list)
    audience_scope: Mapped[str] = mapped_column(String(24), nullable=False, default="ADULT")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")


class ExamCycle(Base):
    __tablename__ = "exam_cycles"
    __table_args__ = (
        UniqueConstraint("track_id", "cycle_key", name="uq_exam_cycle_key"),
        Index("ix_exam_cycles_track_status", "track_id", "status"),
        CheckConstraint(
            "exam_end IS NULL OR (exam_start IS NOT NULL AND exam_end >= exam_start)",
            name="ck_exam_cycle_dates",
        ),
        CheckConstraint(
            "(exam_start IS NULL AND exam_end IS NULL AND date_precision = 'UNKNOWN') OR "
            "(exam_start IS NOT NULL AND date_precision = 'DAY' "
            "AND source_url IS NOT NULL AND verified_at IS NOT NULL)",
            name="ck_exam_cycle_date_source",
        ),
        CheckConstraint(
            "date_certainty IN ('UNKNOWN', 'TENTATIVE', 'CONFIRMED') AND "
            "(date_certainty = 'UNKNOWN' OR exam_start IS NOT NULL)",
            name="ck_exam_cycle_date_certainty",
        ),
        CheckConstraint(
            "source_url IS NULL OR source_url LIKE 'https://%'",
            name="ck_exam_cycle_source_https",
        ),
        CheckConstraint(
            "review_state != 'APPROVED' OR (source_url IS NOT NULL AND "
            "verified_at IS NOT NULL AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_exam_cycle_approved_review",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    track_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exam_tracks.id", ondelete="RESTRICT"), nullable=False
    )
    cycle_key: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")
    review_state: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    date_precision: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    date_certainty: Mapped[str] = mapped_column(
        String(16), nullable=False, default="UNKNOWN", server_default="UNKNOWN"
    )
    exam_start: Mapped[Optional[date]] = mapped_column(Date)
    exam_end: Mapped[Optional[date]] = mapped_column(Date)
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    source_published_on: Mapped[Optional[date]] = mapped_column(Date)
    source_retrieved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    source_sha256: Mapped[Optional[str]] = mapped_column(String(64))
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class ExamCycleNoticeHistory(Base):
    __tablename__ = "exam_cycle_notice_history"
    __table_args__ = (
        Index("ix_exam_cycle_notice_history_cycle_reviewed", "cycle_id", "reviewed_at"),
        CheckConstraint(
            "source_url LIKE 'https://%'", name="ck_exam_cycle_notice_source_https"
        ),
        CheckConstraint(
            "source_sha256 IS NULL OR length(source_sha256) = 64",
            name="ck_exam_cycle_notice_sha256_length",
        ),
        CheckConstraint(
            "exam_end IS NULL OR (exam_start IS NOT NULL AND exam_end >= exam_start)",
            name="ck_exam_cycle_notice_dates",
        ),
        CheckConstraint(
            "(exam_start IS NULL AND exam_end IS NULL AND date_precision = 'UNKNOWN') OR "
            "(exam_start IS NOT NULL AND date_precision = 'DAY')",
            name="ck_exam_cycle_notice_date_precision",
        ),
        CheckConstraint(
            "date_certainty IN ('UNKNOWN', 'TENTATIVE', 'CONFIRMED') AND "
            "(date_certainty = 'UNKNOWN' OR exam_start IS NOT NULL)",
            name="ck_exam_cycle_notice_date_certainty",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exam_cycles.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    date_precision: Mapped[str] = mapped_column(String(16), nullable=False)
    date_certainty: Mapped[str] = mapped_column(String(16), nullable=False)
    exam_start: Mapped[Optional[date]] = mapped_column(Date)
    exam_end: Mapped[Optional[date]] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_published_on: Mapped[Optional[date]] = mapped_column(Date)
    source_retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_sha256: Mapped[Optional[str]] = mapped_column(String(64))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reviewed_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    correction_reason: Mapped[Optional[str]] = mapped_column(Text)


class UserExamGoal(Base):
    __tablename__ = "user_exam_goals"
    __table_args__ = (
        UniqueConstraint("user_id", "cycle_id", name="uq_user_exam_goal"),
        Index("ix_user_exam_goals_user_active", "user_id", "active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exam_cycles.id", ondelete="RESTRICT"), nullable=False
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    preferred_language: Mapped[Optional[str]] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SyllabusVersion(Base):
    __tablename__ = "syllabus_versions"
    __table_args__ = (
        UniqueConstraint("cycle_id", "version_number", name="uq_syllabus_cycle_version"),
        Index(
            "uq_syllabus_current_cycle", "cycle_id", unique=True,
            postgresql_where=sa_text("is_current"), sqlite_where=sa_text("is_current"),
        ),
        CheckConstraint(
            "review_state IN ('DRAFT', 'APPROVED') AND "
            "(NOT is_current OR review_state = 'APPROVED')",
            name="ck_syllabus_current_approved",
        ),
        CheckConstraint(
            "review_state != 'APPROVED' OR (source_url IS NOT NULL AND "
            "source_url LIKE 'https://%' AND source_sha256 IS NOT NULL AND "
            "verified_at IS NOT NULL AND "
            "reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_syllabus_approved_review",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exam_cycles.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    scope: Mapped[str] = mapped_column(String(200), nullable=False)
    is_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_state: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    source_sha256: Mapped[Optional[str]] = mapped_column(String(64))
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class SyllabusNode(Base):
    __tablename__ = "syllabus_nodes"
    __table_args__ = (
        UniqueConstraint("version_id", "code", name="uq_syllabus_node_code"),
        UniqueConstraint("version_id", "id", name="uq_syllabus_node_version_id"),
        ForeignKeyConstraint(
            ["version_id", "parent_id"], ["syllabus_nodes.version_id", "syllabus_nodes.id"],
            name="fk_syllabus_node_parent", ondelete="RESTRICT",
        ),
        CheckConstraint("parent_id IS NULL OR parent_id != id", name="ck_syllabus_node_parent"),
        Index("ix_syllabus_nodes_version_parent", "version_id", "parent_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("syllabus_versions.id", ondelete="RESTRICT"), nullable=False
    )
    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid(as_uuid=True))
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class QuestionExamMap(Base):
    __tablename__ = "question_exam_map"
    __table_args__ = (
        UniqueConstraint("question_version_id", "node_id", name="uq_question_exam_node"),
        Index("ix_question_exam_map_node_version", "node_id", "question_version_id"),
        CheckConstraint(
            "review_state IN ('DRAFT', 'APPROVED') AND "
            "(review_state != 'APPROVED' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))",
            name="ck_question_exam_map_review",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    question_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("question_versions.id", ondelete="RESTRICT"), nullable=False
    )
    node_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("syllabus_nodes.id", ondelete="RESTRICT"), nullable=False
    )
    review_state: Mapped[str] = mapped_column(String(24), nullable=False, default="DRAFT")
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

