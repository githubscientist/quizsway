"""Create canonical question identities, versions, keys, and references."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001_canonical_question_bank"
down_revision = None
branch_labels = None
depends_on = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "questions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_table(
        "question_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "question_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("questions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("question_type", sa.String(length=32), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("options", json_type, nullable=False),
        sa.Column("difficulty", sa.String(length=16)),
        sa.Column("status", sa.String(length=24), server_default="DRAFT", nullable=False),
        sa.Column("explanation", sa.Text()),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "supersedes_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("question_versions.id"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("question_id", "version_number", name="uq_question_version_number"),
    )
    op.create_table(
        "question_answer_keys",
        sa.Column(
            "question_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("question_versions.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("answer_data", json_type, nullable=False),
    )
    op.create_table(
        "question_references",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "question_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("question_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("source_url", sa.Text()),
        sa.Column("accessed_on", sa.Date()),
    )
    op.create_index(
        "ix_question_versions_question_status",
        "question_versions",
        ["question_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_question_versions_question_status", table_name="question_versions")
    op.drop_table("question_references")
    op.drop_table("question_answer_keys")
    op.drop_table("question_versions")
    op.drop_table("questions")

