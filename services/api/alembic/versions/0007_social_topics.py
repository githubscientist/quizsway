"""Add independent social topics and question associations."""

import sqlalchemy as sa

from alembic import op

revision = "0007_social_topics"
down_revision = "0006_syllabus_practice"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "topics",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "user_topics",
        sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("topic_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "topics.id", ondelete="RESTRICT"), primary_key=True),
        sa.UniqueConstraint("user_id", "topic_id", name="uq_user_topic"),
    )
    op.create_index("ix_user_topics_topic_user", "user_topics", ["topic_id", "user_id"])
    op.create_table(
        "question_topics",
        sa.Column("question_version_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "question_versions.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("topic_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "topics.id", ondelete="RESTRICT"), primary_key=True),
    )
    op.create_index(
        "ix_question_topics_topic_version", "question_topics", ["topic_id", "question_version_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_question_topics_topic_version", table_name="question_topics")
    op.drop_table("question_topics")
    op.drop_index("ix_user_topics_topic_user", table_name="user_topics")
    op.drop_table("user_topics")
    op.drop_table("topics")
