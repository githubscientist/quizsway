import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    UniqueConstraint,
    create_engine,
)

from app.migration_checks import object_filter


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
