import pytest
from pydantic import ValidationError

from app.core.staff_permissions import can_change_role, can_manage_role, can_view_staff
from app.db.models import StaffRole
from app.schemas.staff import StaffRoleUpdate, StaffStatusUpdate


@pytest.mark.parametrize("actor", list(StaffRole))
@pytest.mark.parametrize("target", list(StaffRole))
def test_manage_policy(actor, target):
    expected = (
        actor == StaffRole.owner
        and target != StaffRole.owner
        or actor == StaffRole.admin
        and target not in {StaffRole.owner, StaffRole.admin}
    )
    assert can_manage_role(actor, target) == expected
    assert not can_change_role(actor, target, StaffRole.owner)


@pytest.mark.parametrize("actor", list(StaffRole))
def test_directory_policy(actor):
    assert can_view_staff(actor) == (
        actor in {StaffRole.owner, StaffRole.admin, StaffRole.manager}
    )


def test_reject_owner_and_non_boolean():
    with pytest.raises(ValidationError):
        StaffRoleUpdate(role="owner")
    with pytest.raises(ValidationError):
        StaffStatusUpdate(is_active="true")
