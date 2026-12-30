from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.core.menu_permissions import MenuPermission, has_menu_permission
from app.db.models import (
    MenuAddonGroup,
    MenuAddonOption,
    MenuCategory,
    MenuItem,
    MenuItemImage,
    MenuItemVariant,
    StaffRole,
)
from app.schemas.menu import (
    MenuAddonGroupCreate,
    MenuAddonOptionCreate,
    MenuAvailabilityUpdate,
    MenuCategoryCreate,
    MenuImageCreate,
    MenuItemCreate,
    MenuVariantCreate,
)


@pytest.mark.parametrize(
    "model",
    [
        MenuCategory,
        MenuItem,
        MenuItemVariant,
        MenuAddonGroup,
        MenuAddonOption,
        MenuItemImage,
    ],
)
def test_model(model):
    assert {
        "id",
        "restaurant_id",
        "sort_order",
        "is_active",
        "created_at",
        "updated_at",
    } <= set(model.__table__.columns.keys())
    assert "CREATE TABLE" in str(
        CreateTable(model.__table__).compile(dialect=postgresql.dialect())
    )


@pytest.mark.parametrize(
    "value", [True, 1.2, "NaN", "Infinity", "-1", "1.001", "10000000000", "bad", None]
)
def test_invalid_price(value):
    with pytest.raises(ValidationError):
        MenuVariantCreate(name="Large", price=value)


@pytest.mark.parametrize("value", ["0", "12.30", 12, Decimal("9999999999.99")])
def test_price(value):
    assert MenuVariantCreate(name=" Large ", price=value).price == Decimal(value)


@pytest.mark.parametrize("name", ["", " ", "a\nb", "x" * 121, 1])
def test_name(name):
    with pytest.raises(ValidationError):
        MenuCategoryCreate(name=name)


def test_defaults():
    assert (
        MenuItemCreate(category_id=uuid4(), name="Rice", price="50").dietary_type
        == "unspecified"
    )
    assert MenuAddonOptionCreate(name="Sauce").price == Decimal("0.00")
    assert MenuImageCreate(storage_path="test/image.png").is_active
    assert MenuAvailabilityUpdate(is_available=False).is_available is False
    assert MenuAddonGroupCreate(name="Extras").max_selections == 1


def test_bounds():
    with pytest.raises(ValidationError):
        MenuAddonGroupCreate(name="Extras", min_selections=2, max_selections=1)


@pytest.mark.parametrize("role", list(StaffRole))
@pytest.mark.parametrize("permission", list(MenuPermission))
def test_permissions(role, permission):
    expected = (
        role.value in {"owner", "admin", "manager"}
        or permission == MenuPermission.VIEW
        or (role == StaffRole.kitchen and permission == MenuPermission.AVAILABILITY)
    )
    assert has_menu_permission(role, permission) == expected


def test_invalid_permissions():
    assert not has_menu_permission("owner", MenuPermission.VIEW)
    assert not has_menu_permission(StaffRole.owner, "view_menu")
