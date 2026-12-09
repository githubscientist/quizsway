"""Add exam authorities, tracks, cycles, and private goals."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0004_exam_catalogue"
down_revision = "0003_link_quiz_first_attempt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(JSONB(), "postgresql")
    op.create_table(
        "exam_authorities",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("official_url", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.CheckConstraint("official_url LIKE 'https://%'", name="ck_exam_authority_https"),
    )
    op.create_table(
        "exam_tracks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("authority_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "exam_authorities.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("aliases", json_type, nullable=False),
        sa.Column("languages", json_type, nullable=False),
        sa.Column("audience_scope", sa.String(24), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
    )
    op.create_table(
        "exam_cycles",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("track_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "exam_tracks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("cycle_key", sa.String(64), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("review_state", sa.String(24), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("date_precision", sa.String(16), nullable=False),
        sa.Column("exam_start", sa.Date()),
        sa.Column("exam_end", sa.Date()),
        sa.Column("source_url", sa.Text()),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "users.id", ondelete="RESTRICT")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("track_id", "cycle_key", name="uq_exam_cycle_key"),
        sa.CheckConstraint(
            "exam_end IS NULL OR (exam_start IS NOT NULL AND exam_end >= exam_start)",
            name="ck_exam_cycle_dates",
        ),
        sa.CheckConstraint(
            "(exam_start IS NULL AND exam_end IS NULL AND date_precision = 'UNKNOWN') OR "
            "(exam_start IS NOT NULL AND date_precision = 'DAY' "
            "AND source_url IS NOT NULL AND verified_at IS NOT NULL)",
            name="ck_exam_cycle_date_source",
        ),
        sa.CheckConstraint(
            "source_url IS NULL OR source_url LIKE 'https://%'",
            name="ck_exam_cycle_source_https",
        ),
        sa.CheckConstraint(
            "review_state != 'APPROVED' OR (source_url IS NOT NULL AND "
            "verified_at IS NOT NULL AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_exam_cycle_approved_review",
        ),
    )
    op.create_table(
        "user_exam_goals",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cycle_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "exam_cycles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("preferred_language", sa.String(16)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "cycle_id", name="uq_user_exam_goal"),
    )
    op.create_index("ix_exam_cycles_track_status", "exam_cycles", ["track_id", "status"])
    op.create_index("ix_user_exam_goals_user_active", "user_exam_goals", ["user_id", "active"])


def downgrade() -> None:
    op.drop_index("ix_user_exam_goals_user_active", table_name="user_exam_goals")
    op.drop_table("user_exam_goals")
    op.drop_index("ix_exam_cycles_track_status", table_name="exam_cycles")
    op.drop_table("exam_cycles")
    op.drop_table("exam_tracks")
    op.drop_table("exam_authorities")
