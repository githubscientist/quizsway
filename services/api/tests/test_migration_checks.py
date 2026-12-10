from pathlib import Path
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    UniqueConstraint,
    create_engine,
    select,
)
from sqlalchemy.orm import Session

from alembic import command
from app.config import settings
from app.migration_checks import object_filter
from app.models import Question, QuestionVersion, Quiz, User


@pytest.mark.parametrize(
    ("matching_primary_key", "expected_constraints"),
    [(True, {"uq_topic_only"}), (False, {"uq_topic_only", "uq_user_topic"})],
)
def test_autogenerate_only_ignores_unique_enforced_by_existing_primary_key(
    matching_primary_key, expected_constraints
):
    engine = create_engine("sqlite://")
    actual = MetaData()
    Table(
        "user_topics", actual,
        Column("user_id", Integer, nullable=False),
        Column("topic_id", Integer, nullable=False),
        PrimaryKeyConstraint(*(
            ("user_id", "topic_id") if matching_primary_key else ("user_id",)
        )),
    )
    expected = MetaData()
    Table(
        "user_topics", expected,
        Column("user_id", Integer, nullable=False),
        Column("topic_id", Integer, nullable=False),
        PrimaryKeyConstraint("user_id", "topic_id"),
        UniqueConstraint("user_id", "topic_id", name="uq_user_topic"),
        UniqueConstraint("topic_id", name="uq_topic_only"),
    )
    actual.create_all(engine)
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"include_object": object_filter(connection)}
        )
        differences = compare_metadata(context, expected)
    assert {
        difference[1].name for difference in differences if difference[0] == "add_constraint"
    } == expected_constraints
    engine.dispose()


def test_comment_migrations_preserve_existing_comments(tmp_path, monkeypatch):
    database_url = f"sqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setattr(settings, "database_url", database_url)
    api_dir = Path(__file__).resolve().parents[1]
    config = Config(str(api_dir / "alembic.ini"))
    config.set_main_option("script_location", str(api_dir / "alembic"))
    command.upgrade(config, "0015_timed_mocks")
    engine = create_engine(database_url)
    question_id, version_id, quiz_id, user_id = (uuid4() for _ in range(4))
    with Session(engine) as session:
        session.add_all([
            Question(id=question_id),
            QuestionVersion(
                id=version_id, question_id=question_id, version_number=1,
                question_type="SINGLE_CHOICE", language="en", stem="Question",
                options=[{"id": "a", "text": "Answer"}], status="APPROVED",
                content_hash="test",
            ),
            Quiz(id=quiz_id, lifecycle="PUBLISHED", visibility="PUBLIC",
                 question_version_id=version_id),
            User(id=user_id, firebase_uid="migration-user", handle_normalized="migration-user"),
        ])
        session.commit()
    comments = Table("quiz_comments", MetaData(), autoload_with=engine)
    with engine.begin() as connection:
        connection.execute(comments.insert().values(
            id=1, quiz_id=quiz_id.hex, author_id=user_id.hex, body="Existing", status="VISIBLE",
        ))
        connection.execute(comments.insert().values(
            id=2, quiz_id=quiz_id.hex, author_id=user_id.hex, parent_id=1,
            body="Existing reply", status="VISIBLE",
        ))
    command.upgrade(config, "0016_comment_idempotency")
    migrated = Table("quiz_comments", MetaData(), autoload_with=engine)
    with engine.begin() as connection:
        rows = connection.execute(
            select(migrated.c.id, migrated.c.parent_id, migrated.c.body,
                   migrated.c.idempotency_key, migrated.c.request_hash).order_by(migrated.c.id)
        ).all()
        connection.execute(
            migrated.update().where(migrated.c.id == 1).values(
                idempotency_key="a" * 32, request_hash="b" * 64
            )
        )
    assert rows == [(1, None, "Existing", None, None), (2, 1, "Existing reply", None, None)]
    command.upgrade(config, "head")
    command.check(config)
    migrated = Table("quiz_comments", MetaData(), autoload_with=engine)
    with engine.connect() as connection:
        rows = connection.execute(
            select(migrated.c.id, migrated.c.parent_id, migrated.c.body,
                   migrated.c.idempotency_key, migrated.c.request_hash,
                   migrated.c.edit_revision).order_by(migrated.c.id)
        ).all()
    assert rows == [
        (1, None, "Existing", "a" * 32, "b" * 64, 0),
        (2, 1, "Existing reply", None, None, 0),
    ]
    engine.dispose()
