import importlib.util
from io import StringIO
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db import models


@pytest.mark.parametrize(
    "name",
    [
        "customer_sessions",
        "carts",
        "cart_items",
        "cart_item_addons",
        "order_item_addons",
        "order_status_history",
        "order_counters",
    ],
)
def test_new_table_registered(name):
    table = models.Base.metadata.tables[name]
    assert table.primary_key.columns
    assert "restaurant_id" in table.c
    assert "CREATE TABLE" in str(
        CreateTable(table).compile(dialect=postgresql.dialect())
    )


def test_existing_order_mappers_extended():
    assert models.Order.cart_id is not None
    assert models.OrderItem.variant_id is not None
    assert models.Order.__table__.c.total_amount.type.precision == 14
    assert models.OrderItem.__table__.c.unit_price.type.precision == 14


def test_active_cart_partial_unique_index():
    index = next(
        i for i in models.Cart.__table__.indexes if i.name == "ux61_active_cart"
    )
    assert index.unique
    assert str(index.dialect_options["postgresql"]["where"]) == "status = 'active'"


def test_migration_ddl_compiles():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = (
        Path(__file__).resolve().parents[1]
        / "alembic/versions/61af06d1c901_cart_order_foundation.py"
    )
    spec = importlib.util.spec_from_file_location("phase61_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = StringIO()
    context = MigrationContext.configure(
        dialect=postgresql.dialect(), opts={"as_sql": True, "output_buffer": output}
    )
    with Operations.context(context):
        module.upgrade()
        module.downgrade()
    sql = output.getvalue()
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "phase61_line_guard" in sql
    assert "DROP TABLE" in sql
    assert "uq61_order_idempotency" in sql


@pytest.mark.parametrize(
    "name",
    [
        "fk61_cart_variant",
        "fk61_cart_item_addons_group",
        "fk61_order_item_addons_option",
        "fk61_order_cart",
    ],
)
def test_scope_constraint_exists(name):
    assert any(
        c.name == name
        for t in models.Base.metadata.tables.values()
        for c in t.constraints
        if isinstance(c, sa.ForeignKeyConstraint)
    )
