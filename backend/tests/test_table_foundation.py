import pytest
from pydantic import ValidationError

from app.core.table_permissions import TablePermission, has_table_permission
from app.core.table_qr import generate_table_qr_token, valid_table_qr_token
from app.db.models import RestaurantTable, StaffRole
from app.schemas.tables import (
    TableBulkCreate,
    TableCreate,
    TableStatusUpdate,
    TableUpdate,
)


def test_model_columns():
    assert {
        "table_name",
        "section",
        "qr_version",
        "qr_rotated_at",
        "is_active",
        "created_at",
        "updated_at",
    } <= set(RestaurantTable.__table__.columns.keys())


@pytest.mark.parametrize("number", [0, -1, 1000000, True, "1"])
def test_invalid_number(number):
    with pytest.raises(ValidationError):
        TableCreate(table_number=number)


@pytest.mark.parametrize("capacity", [0, 101, False, "4"])
def test_invalid_capacity(capacity):
    with pytest.raises(ValidationError):
        TableCreate(table_number=1, capacity=capacity)


def test_defaults():
    assert TableCreate(table_number=1, table_name=" VIP ").model_dump() == {
        "table_number": 1,
        "capacity": 4,
        "table_name": "VIP",
        "section": None,
    }


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"capacity": None},
        {"table_number": None},
        {"section": " "},
        {"table_name": "a\nb"},
        {"qr_token": "x"},
    ],
)
def test_invalid_patch(data):
    with pytest.raises(ValidationError):
        TableUpdate(**data)


def test_clear_label():
    assert TableUpdate(section=None).model_dump(exclude_unset=True) == {"section": None}


def test_status_strict():
    with pytest.raises(ValidationError):
        TableStatusUpdate(is_active="true")


def test_duplicate_bulk():
    with pytest.raises(ValidationError):
        TableBulkCreate(tables=[TableCreate(table_number=1)] * 2)


@pytest.mark.parametrize("role", list(StaffRole))
@pytest.mark.parametrize("permission", list(TablePermission))
def test_permissions(role, permission):
    allowed = {
        "owner": set(TablePermission),
        "admin": set(TablePermission),
        "manager": {TablePermission.VIEW, TablePermission.EDIT, TablePermission.STATUS},
        "waiter": {TablePermission.VIEW},
        "cashier": {TablePermission.VIEW},
        "kitchen": set(),
        "staff": set(),
    }
    assert has_table_permission(role, permission) == (permission in allowed[role.value])


def test_invalid_permissions():
    assert not has_table_permission("owner", TablePermission.VIEW)
    assert not has_table_permission(StaffRole.owner, "view_tables")


def test_tokens():
    tokens = {generate_table_qr_token() for _ in range(100)}
    assert len(tokens) == 100
    assert all(valid_table_qr_token(token) for token in tokens)
    assert not valid_table_qr_token(None)
    assert not valid_table_qr_token("short")
