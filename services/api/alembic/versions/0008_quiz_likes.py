"""Add per-user quiz likes."""

import sqlalchemy as sa

from alembic import op

revision = "0008_quiz_likes"
down_revision = "0007_social_topics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quiz_likes",
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("quiz_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "quizzes.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_quiz_likes_quiz_id", "quiz_likes", ["quiz_id"])


def downgrade() -> None:
    op.drop_index("ix_quiz_likes_quiz_id", table_name="quiz_likes")
    op.drop_table("quiz_likes")
