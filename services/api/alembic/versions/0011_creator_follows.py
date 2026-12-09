"""Add learner-to-creator follow relationships."""

import sqlalchemy as sa

from alembic import op

revision = "0011_creator_follows"
down_revision = "0010_comments_safety"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_follows",
        sa.Column("follower_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("followed_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "follower_id != followed_id", name="ck_user_follow_not_self"
        ),
        sa.ForeignKeyConstraint(["follower_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["followed_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("follower_id", "followed_id"),
    )
    op.create_index(
        "ix_user_follows_followed_follower",
        "user_follows",
        ["followed_id", "follower_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_follows_followed_follower", table_name="user_follows")
    op.drop_table("user_follows")
