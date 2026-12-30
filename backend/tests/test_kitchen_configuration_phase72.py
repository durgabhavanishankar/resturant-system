from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.api.routes.kitchen import router
from app.core.kitchen_permissions import allowed
from app.db.models import StaffRole
from app.schemas.kitchen import AssignmentCreate, SettingsUpdate, StationCreate


@pytest.mark.parametrize("role", list(StaffRole))
@pytest.mark.parametrize("write", [True, False])
def test_permissions(role, write):
    expected = role.value in (
        {"owner", "admin", "manager"}
        if write
        else {"owner", "admin", "manager", "kitchen", "waiter"}
    )
    assert allowed(role, write) == expected


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_invalid_name(name):
    with pytest.raises(ValidationError):
        StationCreate(name=name)


def test_trim():
    assert StationCreate(name=" Main ").name == "Main"


@pytest.mark.parametrize("both", [True, False])
def test_assignment_xor(both):
    with pytest.raises(ValidationError):
        AssignmentCreate(
            station_id=uuid4(),
            menu_item_id=uuid4() if both else None,
            category_id=uuid4() if both else None,
        )


@pytest.mark.parametrize("minutes", [0, 1441, "20", True])
def test_invalid_minutes(minutes):
    with pytest.raises(ValidationError):
        SettingsUpdate(target_minutes=minutes)


def test_inventory():
    assert len(router.routes) == 12

    inventory = {
        (route.path, method) for route in router.routes for method in route.methods
    }

    prefix = "/api/v1/restaurants/{restaurant_id}/kitchen"

    assert (
        prefix + "/stations/{oid}/activate",
        "POST",
    ) in inventory

    assert (
        prefix + "/stations/{oid}/deactivate",
        "POST",
    ) in inventory
