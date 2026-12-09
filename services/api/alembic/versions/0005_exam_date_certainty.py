"""Record exam date certainty without assuming old dates are confirmed."""

import sqlalchemy as sa

from alembic import op

revision = "0005_exam_date_certainty"
down_revision = "0004_exam_catalogue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("exam_cycles") as batch:
        batch.add_column(sa.Column(
            "date_certainty", sa.String(16), nullable=False, server_default="UNKNOWN"
        ))
        batch.add_column(sa.Column("source_sha256", sa.String(64)))
        batch.create_check_constraint(
            "ck_exam_cycle_date_certainty",
            "date_certainty IN ('UNKNOWN', 'TENTATIVE', 'CONFIRMED') AND "
            "(date_certainty = 'UNKNOWN' OR exam_start IS NOT NULL)",
        )


def downgrade() -> None:
    with op.batch_alter_table("exam_cycles") as batch:
        batch.drop_constraint("ck_exam_cycle_date_certainty", type_="check")
        batch.drop_column("source_sha256")
        batch.drop_column("date_certainty")
