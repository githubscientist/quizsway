"""Add private timed mock snapshots and attempts."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0015_timed_mocks"
down_revision = "0014_exam_practice_series"
branch_labels = None
depends_on = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.create_table(
        "timed_mocks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "cycle_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("exam_cycles.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("correct_points", sa.Integer(), nullable=False),
        sa.Column("incorrect_penalty", sa.Integer(), nullable=False),
        sa.Column("questions", json_type, nullable=False),
        sa.Column(
            "published_by", sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("duration_seconds BETWEEN 60 AND 14400", name="ck_mock_duration"),
        sa.CheckConstraint(
            "correct_points > 0 AND incorrect_penalty >= 0", name="ck_mock_points",
        ),
    )
    op.create_index("ix_timed_mocks_cycle_id", "timed_mocks", ["cycle_id", "id"])
    op.create_table(
        "timed_mock_attempts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "mock_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("timed_mocks.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "user_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("answers", json_type, nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("score", sa.Integer()),
        sa.UniqueConstraint("mock_id", "user_id", name="uq_mock_attempt_user"),
        sa.CheckConstraint("revision >= 0", name="ck_mock_attempt_revision"),
        sa.CheckConstraint(
            "(submitted_at IS NULL AND score IS NULL) OR "
            "(submitted_at IS NOT NULL AND score IS NOT NULL)",
            name="ck_mock_attempt_result",
        ),
    )


def downgrade() -> None:
    op.drop_table("timed_mock_attempts")
    op.drop_index("ix_timed_mocks_cycle_id", table_name="timed_mocks")
    op.drop_table("timed_mocks")
