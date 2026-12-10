from typing import Callable, Optional

from sqlalchemy import UniqueConstraint, inspect
from sqlalchemy.engine import Connection
from sqlalchemy.schema import SchemaItem


def object_filter(
    connection: Connection,
) -> Callable[[SchemaItem, Optional[str], str, bool, Optional[SchemaItem]], bool]:
    inspector = inspect(connection)

    def include_object(
        object_: SchemaItem,
        name: Optional[str],
        type_: str,
        reflected: bool,
        compare_to: Optional[SchemaItem],
    ) -> bool:
        if (
            type_ == "unique_constraint" and not reflected and compare_to is None
            and name == "uq_user_topic" and isinstance(object_, UniqueConstraint)
            and object_.table.name == "user_topics"
            and inspector.has_table(object_.table.name, schema=object_.table.schema)
        ):
            primary_key = inspector.get_pk_constraint(
                object_.table.name, schema=object_.table.schema
            )
            # PostgreSQL may merge the redundant unique constraint into the primary key.
            if list(object_.columns.keys()) == primary_key.get("constrained_columns"):
                return False
        return True

    return include_object
