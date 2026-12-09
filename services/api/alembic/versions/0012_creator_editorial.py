"""Add submission and review history to question versions."""

import sqlalchemy as sa

from alembic import op

revision = "0012_creator_editorial"
down_revision = "0011_creator_follows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "question_versions",
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "question_versions",
        sa.Column("rights_attested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "question_versions",
        sa.Column("rights_statement", sa.Text(), nullable=True),
    )
    op.add_column(
        "question_versions",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "question_versions",
        sa.Column("review_notes", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_question_versions_status_submitted_at",
        "question_versions",
        ["status", "submitted_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_question_versions_status_submitted_at", table_name="question_versions")
    op.drop_column("question_versions", "review_notes")
    op.drop_column("question_versions", "reviewed_at")
    op.drop_column("question_versions", "rights_statement")
    op.drop_column("question_versions", "rights_attested_at")
    op.drop_column("question_versions", "submitted_at")
