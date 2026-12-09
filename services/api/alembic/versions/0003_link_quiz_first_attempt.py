"""Link quizzes to question versions and enforce one first attempt."""

import uuid

import sqlalchemy as sa

from alembic import op

revision = "0003_link_quiz_first_attempt"
down_revision = "0002_users_quizzes_attempts"
branch_labels = None
depends_on = None

DEMO_QUIZ_ID = uuid.UUID("7a0079d6-8712-5fba-9a97-e5708bb0c05c")
DEMO_VERSION_ID = uuid.UUID("91a04c88-f0ba-5e71-a4ce-53fb4e80bee4")


def upgrade() -> None:
    connection = op.get_bind()
    duplicates = connection.execute(sa.text(
        "SELECT COUNT(*) FROM (SELECT user_id, question_version_id FROM quiz_attempts "
        "GROUP BY user_id, question_version_id HAVING COUNT(*) > 1) AS duplicates"
    )).scalar_one()
    if duplicates:
        raise RuntimeError("Duplicate first attempts exist; resolve them before migrating.")

    with op.batch_alter_table("quizzes") as batch:
        batch.add_column(sa.Column("question_version_id", sa.Uuid(as_uuid=True)))
        batch.create_foreign_key(
            "fk_quiz_question_version", "question_versions",
            ["question_version_id"], ["id"], ondelete="RESTRICT",
        )
    quiz = sa.table(
        "quizzes",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("question_version_id", sa.Uuid(as_uuid=True)),
        sa.column("lifecycle", sa.String()),
    )
    version = sa.table(
        "question_versions",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("status", sa.String()),
    )
    if connection.execute(
        sa.select(version.c.id).where(version.c.id == DEMO_VERSION_ID)
    ).first():
        connection.execute(
            version.update().where(version.c.id == DEMO_VERSION_ID, version.c.status == "DRAFT")
            .values(status="DEMO")
        )
        connection.execute(
            quiz.update().where(quiz.c.id == DEMO_QUIZ_ID, quiz.c.lifecycle == "PUBLISHED")
            .values(question_version_id=DEMO_VERSION_ID, lifecycle="DEMO")
        )
    with op.batch_alter_table("quiz_attempts") as batch:
        batch.create_unique_constraint(
            "uq_first_question_attempt", ["user_id", "question_version_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("quiz_attempts") as batch:
        batch.drop_constraint("uq_first_question_attempt", type_="unique")
    with op.batch_alter_table("quizzes") as batch:
        batch.drop_constraint("fk_quiz_question_version", type_="foreignkey")
        batch.drop_column("question_version_id")

