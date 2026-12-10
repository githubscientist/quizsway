"""Add a revision for optimistic comment editing."""

import sqlalchemy as sa

from alembic import op

revision = "0017_comment_edit_revision"
down_revision = "0016_comment_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "quiz_comments",
        sa.Column("edit_revision", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )


def downgrade() -> None:
    op.drop_column("quiz_comments", "edit_revision")
