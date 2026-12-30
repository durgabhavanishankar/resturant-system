import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db import models  # noqa: F401
from app.db.base import Base


@pytest.mark.unit
@pytest.mark.parametrize(
    "name",
    [
        "kitchen_stations",
        "kitchen_station_assignments",
        "kitchen_tickets",
        "kitchen_ticket_items",
        "kitchen_ticket_events",
        "kitchen_settings",
    ],
)
def test_kitchen_metadata(name):
    table = Base.metadata.tables[name]
    assert table.c.restaurant_id.nullable is False
    assert table.primary_key.columns
    assert all(fk.column is not None for fk in table.foreign_keys)
    assert "CREATE TABLE" in str(
        CreateTable(table).compile(dialect=postgresql.dialect())
    )
