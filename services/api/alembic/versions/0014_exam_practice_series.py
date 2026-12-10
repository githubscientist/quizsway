"""Add curated exam practice series."""

import sqlalchemy as sa

from alembic import op

revision = "0014_exam_practice_series"
down_revision = "0013_exam_cycle_notice_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exam_practice_series",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "cycle_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("exam_cycles.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column(
            "published_by", sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_exam_practice_series_cycle_id", "exam_practice_series", ["cycle_id", "id"]
    )
    op.create_table(
        "exam_practice_series_items",
        sa.Column(
            "series_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("exam_practice_series.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column(
            "quiz_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("quizzes.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "question_version_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("question_versions.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.UniqueConstraint("series_id", "quiz_id", name="uq_practice_series_quiz"),
        sa.CheckConstraint("position >= 0", name="ck_practice_series_position"),
    )


def downgrade() -> None:
    op.drop_table("exam_practice_series_items")
    op.drop_index("ix_exam_practice_series_cycle_id", table_name="exam_practice_series")
    op.drop_table("exam_practice_series")
