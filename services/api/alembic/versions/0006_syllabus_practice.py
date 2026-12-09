"""Add cycle-specific syllabus versions and reviewed question mappings."""

import sqlalchemy as sa

from alembic import op

revision = "0006_syllabus_practice"
down_revision = "0005_exam_date_certainty"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("question_versions") as batch:
        batch.add_column(sa.Column("reviewed_by", sa.Uuid(as_uuid=True)))
        batch.create_foreign_key(
            "fk_question_version_reviewer", "users", ["reviewed_by"], ["id"], ondelete="RESTRICT"
        )
    op.create_table(
        "syllabus_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("cycle_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "exam_cycles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(200), nullable=False),
        sa.Column("is_complete", sa.Boolean(), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("review_state", sa.String(24), nullable=False),
        sa.Column("source_url", sa.Text()),
        sa.Column("source_sha256", sa.String(64)),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("reviewed_by", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "users.id", ondelete="RESTRICT")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("cycle_id", "version_number", name="uq_syllabus_cycle_version"),
        sa.CheckConstraint(
            "review_state IN ('DRAFT', 'APPROVED') AND "
            "(NOT is_current OR review_state = 'APPROVED')",
            name="ck_syllabus_current_approved",
        ),
        sa.CheckConstraint(
            "review_state != 'APPROVED' OR (source_url IS NOT NULL AND "
            "source_url LIKE 'https://%' AND source_sha256 IS NOT NULL AND "
            "verified_at IS NOT NULL AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_syllabus_approved_review",
        ),
    )
    op.create_index(
        "uq_syllabus_current_cycle", "syllabus_versions", ["cycle_id"], unique=True,
        postgresql_where=sa.text("is_current"), sqlite_where=sa.text("is_current"),
    )
    op.create_table(
        "syllabus_nodes",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("version_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "syllabus_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("parent_id", sa.Uuid(as_uuid=True)),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("version_id", "code", name="uq_syllabus_node_code"),
        sa.UniqueConstraint("version_id", "id", name="uq_syllabus_node_version_id"),
        sa.ForeignKeyConstraint(
            ["version_id", "parent_id"], ["syllabus_nodes.version_id", "syllabus_nodes.id"],
            name="fk_syllabus_node_parent", ondelete="RESTRICT",
        ),
        sa.CheckConstraint("parent_id IS NULL OR parent_id != id", name="ck_syllabus_node_parent"),
    )
    op.create_index(
        "ix_syllabus_nodes_version_parent", "syllabus_nodes", ["version_id", "parent_id"]
    )
    op.create_table(
        "question_exam_map",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("question_version_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "question_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("node_id", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "syllabus_nodes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("review_state", sa.String(24), nullable=False),
        sa.Column("reviewed_by", sa.Uuid(as_uuid=True), sa.ForeignKey(
            "users.id", ondelete="RESTRICT")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("question_version_id", "node_id", name="uq_question_exam_node"),
        sa.CheckConstraint(
            "review_state IN ('DRAFT', 'APPROVED') AND "
            "(review_state != 'APPROVED' OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL))",
            name="ck_question_exam_map_review",
        ),
    )
    op.create_index(
        "ix_question_exam_map_node_version", "question_exam_map", ["node_id", "question_version_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_question_exam_map_node_version", table_name="question_exam_map")
    op.drop_table("question_exam_map")
    op.drop_index("ix_syllabus_nodes_version_parent", table_name="syllabus_nodes")
    op.drop_table("syllabus_nodes")
    op.drop_index("uq_syllabus_current_cycle", table_name="syllabus_versions")
    op.drop_table("syllabus_versions")
    with op.batch_alter_table("question_versions") as batch:
        batch.drop_constraint("fk_question_version_reviewer", type_="foreignkey")
        batch.drop_column("reviewed_by")
