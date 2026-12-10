"""Record verified exam-cycle notice history."""

import uuid

import sqlalchemy as sa

from alembic import op

revision = "0013_exam_cycle_notice_history"
down_revision = "0012_creator_editorial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("exam_cycles", sa.Column("source_published_on", sa.Date(), nullable=True))
    op.add_column(
        "exam_cycles", sa.Column("source_retrieved_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(sa.text(
        "UPDATE exam_cycles SET source_retrieved_at = verified_at "
        "WHERE source_retrieved_at IS NULL AND verified_at IS NOT NULL"
    ))
    op.create_table(
        "exam_cycle_notice_history",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "cycle_id", sa.Uuid(as_uuid=True),
            sa.ForeignKey("exam_cycles.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("date_precision", sa.String(16), nullable=False),
        sa.Column("date_certainty", sa.String(16), nullable=False),
        sa.Column("exam_start", sa.Date()),
        sa.Column("exam_end", sa.Date()),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_published_on", sa.Date()),
        sa.Column("source_retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_sha256", sa.String(64)),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "reviewed_by", sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("correction_reason", sa.Text()),
        sa.CheckConstraint("source_url LIKE 'https://%'", name="ck_exam_cycle_notice_source_https"),
        sa.CheckConstraint(
            "source_sha256 IS NULL OR length(source_sha256) = 64",
            name="ck_exam_cycle_notice_sha256_length",
        ),
        sa.CheckConstraint(
            "exam_end IS NULL OR (exam_start IS NOT NULL AND exam_end >= exam_start)",
            name="ck_exam_cycle_notice_dates",
        ),
        sa.CheckConstraint(
            "(exam_start IS NULL AND exam_end IS NULL AND date_precision = 'UNKNOWN') OR "
            "(exam_start IS NOT NULL AND date_precision = 'DAY')",
            name="ck_exam_cycle_notice_date_precision",
        ),
        sa.CheckConstraint(
            "date_certainty IN ('UNKNOWN', 'TENTATIVE', 'CONFIRMED') AND "
            "(date_certainty = 'UNKNOWN' OR exam_start IS NOT NULL)",
            name="ck_exam_cycle_notice_date_certainty",
        ),
    )
    op.create_index(
        "ix_exam_cycle_notice_history_cycle_reviewed",
        "exam_cycle_notice_history",
        ["cycle_id", "reviewed_at"],
    )

    connection = op.get_bind()
    cycles = sa.table(
        "exam_cycles",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("status", sa.String(32)),
        sa.column("date_precision", sa.String(16)),
        sa.column("date_certainty", sa.String(16)),
        sa.column("exam_start", sa.Date()),
        sa.column("exam_end", sa.Date()),
        sa.column("source_url", sa.Text()),
        sa.column("source_published_on", sa.Date()),
        sa.column("source_retrieved_at", sa.DateTime(timezone=True)),
        sa.column("source_sha256", sa.String(64)),
        sa.column("verified_at", sa.DateTime(timezone=True)),
        sa.column("reviewed_by", sa.Uuid(as_uuid=True)),
        sa.column("reviewed_at", sa.DateTime(timezone=True)),
        sa.column("review_state", sa.String(24)),
    )
    history = sa.table(
        "exam_cycle_notice_history",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("cycle_id", sa.Uuid(as_uuid=True)),
        sa.column("status", sa.String(32)),
        sa.column("date_precision", sa.String(16)),
        sa.column("date_certainty", sa.String(16)),
        sa.column("exam_start", sa.Date()),
        sa.column("exam_end", sa.Date()),
        sa.column("source_url", sa.Text()),
        sa.column("source_published_on", sa.Date()),
        sa.column("source_retrieved_at", sa.DateTime(timezone=True)),
        sa.column("source_sha256", sa.String(64)),
        sa.column("verified_at", sa.DateTime(timezone=True)),
        sa.column("reviewed_by", sa.Uuid(as_uuid=True)),
        sa.column("reviewed_at", sa.DateTime(timezone=True)),
    )
    rows = connection.execute(sa.select(
        cycles.c.id, cycles.c.status, cycles.c.date_precision, cycles.c.date_certainty,
        cycles.c.exam_start, cycles.c.exam_end, cycles.c.source_url,
        cycles.c.source_published_on, cycles.c.source_retrieved_at, cycles.c.source_sha256,
        cycles.c.verified_at, cycles.c.reviewed_by, cycles.c.reviewed_at,
    ).where(
        cycles.c.review_state == "APPROVED",
        cycles.c.source_url.is_not(None),
        cycles.c.verified_at.is_not(None),
        cycles.c.reviewed_by.is_not(None),
        cycles.c.reviewed_at.is_not(None),
    )).mappings()
    for row in rows:
        connection.execute(history.insert().values(
            id=uuid.uuid4(), cycle_id=row["id"], status=row["status"],
            date_precision=row["date_precision"], date_certainty=row["date_certainty"],
            exam_start=row["exam_start"], exam_end=row["exam_end"],
            source_url=row["source_url"], source_published_on=row["source_published_on"],
            source_retrieved_at=row["source_retrieved_at"] or row["verified_at"],
            source_sha256=row["source_sha256"], verified_at=row["verified_at"],
            reviewed_by=row["reviewed_by"], reviewed_at=row["reviewed_at"],
        ))


def downgrade() -> None:
    op.drop_index(
        "ix_exam_cycle_notice_history_cycle_reviewed", table_name="exam_cycle_notice_history"
    )
    op.drop_table("exam_cycle_notice_history")
    op.drop_column("exam_cycles", "source_retrieved_at")
    op.drop_column("exam_cycles", "source_published_on")
