"""Add optional idempotency keys to comment creation."""

import sqlalchemy as sa

from alembic import op

revision = "0016_comment_idempotency"
down_revision = "0015_timed_mocks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("quiz_comments", sa.Column("idempotency_key", sa.Uuid(as_uuid=True)))
    op.add_column("quiz_comments", sa.Column("request_hash", sa.String(64)))
    op.create_index(
        "uq_quiz_comments_author_request", "quiz_comments", ["author_id", "idempotency_key"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_quiz_comments_author_request", table_name="quiz_comments")
    op.drop_column("quiz_comments", "request_hash")
    op.drop_column("quiz_comments", "idempotency_key")
