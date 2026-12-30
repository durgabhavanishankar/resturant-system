import pytest
from pydantic import ValidationError

from app.core.staff_permissions import can_manage_role
from app.db.models import StaffRole
from app.schemas.staff import StaffProfileUpdate


def test_invalid_role_denied():
    assert not can_manage_role("owner", StaffRole.waiter)


def test_control_character_rejected():
    with pytest.raises(ValidationError):
        StaffProfileUpdate(full_name="Test\x00Name")
