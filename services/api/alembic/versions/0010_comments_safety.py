"""Add spoiler-gated comments, blocks, and content reports."""

import sqlalchemy as sa

from alembic import op

revision = "0010_comments_safety"
down_revision = "0009_quiz_bookmarks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("community_guidelines_version", sa.String(length=32))
    )
    op.create_table(
        "quiz_comments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("quiz_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("author_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("removal_reason", sa.String(length=240), nullable=True),
        sa.Column("removed_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text(
            "CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text(
            "CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("length(body) <= 1000", name="ck_quiz_comment_body_length"),
        sa.CheckConstraint(
            "status IN ('VISIBLE', 'DELETED', 'REMOVED')", name="ck_quiz_comment_status"
        ),
        sa.ForeignKeyConstraint(["quiz_id"], ["quizzes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_id"], ["quiz_comments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["removed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_quiz_comments_quiz_id_id", "quiz_comments", ["quiz_id", "id"])
    op.create_index("ix_quiz_comments_author_id_id", "quiz_comments", ["author_id", "id"])
    op.create_table(
        "quiz_comment_edits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("comment_id", sa.Integer(), nullable=False),
        sa.Column("editor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("previous_body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text(
            "CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["comment_id"], ["quiz_comments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["editor_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_quiz_comment_edits_comment_id_id", "quiz_comment_edits", ["comment_id", "id"]
    )
    op.create_table(
        "content_reports",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("reporter_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("target_type", sa.String(length=16), nullable=False),
        sa.Column("target_id", sa.String(length=64), nullable=False),
        sa.Column("target_snapshot", sa.Text(), nullable=True),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text(
            "CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("resolved_by_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "target_type IN ('QUIZ', 'COMMENT', 'USER')", name="ck_report_target_type"
        ),
        sa.CheckConstraint("status IN ('OPEN', 'RESOLVED')", name="ck_report_status"),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resolved_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reporter_id", "target_type", "target_id", name="uq_reporter_target"),
    )
    op.create_index(
        "ix_content_reports_status_created", "content_reports", ["status", "created_at"]
    )
    op.create_table(
        "user_blocks",
        sa.Column("blocker_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("blocked_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.CheckConstraint("blocker_id != blocked_user_id", name="ck_user_block_not_self"),
        sa.ForeignKeyConstraint(["blocker_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["blocked_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("blocker_id", "blocked_user_id"),
    )
    op.create_index(
        "ix_user_blocks_blocked_blocker", "user_blocks", ["blocked_user_id", "blocker_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_user_blocks_blocked_blocker", table_name="user_blocks")
    op.drop_table("user_blocks")
    op.drop_index("ix_content_reports_status_created", table_name="content_reports")
    op.drop_table("content_reports")
    op.drop_index("ix_quiz_comment_edits_comment_id_id", table_name="quiz_comment_edits")
    op.drop_table("quiz_comment_edits")
    op.drop_index("ix_quiz_comments_author_id_id", table_name="quiz_comments")
    op.drop_index("ix_quiz_comments_quiz_id_id", table_name="quiz_comments")
    op.drop_table("quiz_comments")
    op.drop_column("users", "community_guidelines_version")
