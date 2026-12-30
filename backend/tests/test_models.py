import pytest
from sqlalchemy import inspect
from sqlalchemy.orm import configure_mappers

from app.db.base import Base
from app.db.models import (
    Invoice,
    MenuCategory,
    MenuItem,
    Order,
    OrderItem,
    Payment,
    Restaurant,
    RestaurantTable,
    StaffAuditEvent,
    StaffInvitation,
    StaffMember,
    TableSession,
)

EXPECTED_MODELS = {
    "restaurants": Restaurant,
    "staff_members": StaffMember,
    "staff_invitations": StaffInvitation,
    "staff_audit_events": StaffAuditEvent,
    "restaurant_tables": RestaurantTable,
    "menu_categories": MenuCategory,
    "menu_items": MenuItem,
    "table_sessions": TableSession,
    "orders": Order,
    "order_items": OrderItem,
    "payments": Payment,
    "invoices": Invoice,
}


@pytest.mark.unit
def test_declarative_base_metadata():
    assert Base.metadata is not None
    assert Base.registry is not None


@pytest.mark.unit
def test_all_required_tables_registered():
    registered_tables = {table.name for table in Base.metadata.tables.values()}

    missing_tables = set(EXPECTED_MODELS) - registered_tables

    assert not missing_tables, f"Missing tables: {sorted(missing_tables)}"


@pytest.mark.unit
@pytest.mark.parametrize(
    "table_name, model",
    list(EXPECTED_MODELS.items()),
)
def test_model_table_mapping(table_name, model):
    mapper = inspect(model)

    assert issubclass(model, Base)
    assert model.__tablename__ == table_name
    assert mapper.local_table.name == table_name
    assert mapper.local_table.metadata is Base.metadata


@pytest.mark.unit
@pytest.mark.parametrize(
    "table_name, model",
    list(EXPECTED_MODELS.items()),
)
def test_model_has_primary_key(table_name, model):
    mapper = inspect(model)

    assert len(mapper.primary_key) >= 1, f"{table_name} has no primary key"

    for column in mapper.primary_key:
        assert column.primary_key is True
        assert column.nullable is False


@pytest.mark.unit
def test_all_orm_mappers_configure_successfully():
    configure_mappers()

    for model in EXPECTED_MODELS.values():
        mapper = inspect(model)

        assert mapper.configured is True


@pytest.mark.unit
def test_all_foreign_keys_reference_valid_columns():
    foreign_key_count = 0

    for table in Base.metadata.tables.values():
        for foreign_key in table.foreign_keys:
            target_column = foreign_key.column

            assert target_column is not None
            assert target_column.table is not None

            assert target_column.table.metadata is Base.metadata

            foreign_key_count += 1

    assert foreign_key_count > 0


@pytest.mark.unit
def test_relationship_targets_are_registered():
    configure_mappers()

    registered_models = set(EXPECTED_MODELS.values())

    for model in registered_models:
        mapper = inspect(model)

        for relationship in mapper.relationships:
            assert relationship.mapper.class_ in registered_models, (
                f"Unregistered relationship target: {model.__name__}.{relationship.key}"
            )


@pytest.mark.unit
def test_database_table_dependency_order():
    sorted_tables = Base.metadata.sorted_tables

    table_names = {table.name for table in sorted_tables}

    assert set(EXPECTED_MODELS).issubset(table_names)
