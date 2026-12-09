"""Add private quiz bookmarks."""

import sqlalchemy as sa

from alembic import op

revision = "0009_quiz_bookmarks"
down_revision = "0008_quiz_likes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quiz_bookmarks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quiz_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["quiz_id"], ["quizzes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "quiz_id", name="uq_quiz_bookmark_user_quiz"),
    )
    op.create_index(
        "ix_quiz_bookmarks_user_id_id", "quiz_bookmarks", ["user_id", "id"]
    )


def downgrade() -> None:
    op.drop_index("ix_quiz_bookmarks_user_id_id", table_name="quiz_bookmarks")
    op.drop_table("quiz_bookmarks")
