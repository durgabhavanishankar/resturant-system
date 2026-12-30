from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.db.models import StaffAuditEvent, StaffInvitation
from app.schemas.staff_audit import StaffAuditResponse, StaffAuditValues
from app.schemas.staff_invitation import StaffInvitationResponse
from app.schemas.staff_query import StaffListQuery
from app.schemas.staff_summary import StaffSummaryResponse


@pytest.mark.unit
@pytest.mark.parametrize(
    "role",
    ["all", "owner", "admin", "manager", "waiter", "kitchen", "cashier", "staff"],
)
def test_staff_query(role):
    query = StaffListQuery(role=role, page="2", search="  name  ")
    assert query.role == role
    assert query.offset == 20
    assert query.search == "name"


@pytest.mark.unit
@pytest.mark.parametrize(
    "data",
    [
        {"role": "root"},
        {"status": "deleted"},
        {"page": 0},
        {"limit": 101},
        {"unknown": True},
    ],
)
def test_invalid_query(data):
    with pytest.raises(ValidationError):
        StaffListQuery(**data)


def invitation():
    now = datetime.now(UTC)
    return dict(
        id=uuid4(),
        restaurant_id=uuid4(),
        email="person@example.com",
        role="manager",
        status="pending",
        invited_by=uuid4(),
        accepted_by=None,
        expires_at=now + timedelta(hours=48),
        accepted_at=None,
        revoked_at=None,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.unit
@pytest.mark.parametrize("status", ["pending", "expired", "accepted", "revoked"])
def test_invitation_lifecycle(status):
    data = invitation()
    data["status"] = status
    if status == "accepted":
        data.update(accepted_by=uuid4(), accepted_at=data["created_at"])
    if status == "revoked":
        data["revoked_at"] = data["created_at"]
    result = StaffInvitationResponse(**data)
    assert result.status == status
    assert "token_hash" not in result.model_dump()


@pytest.mark.unit
@pytest.mark.parametrize("status", ["accepted", "revoked"])
def test_invalid_lifecycle(status):
    with pytest.raises(ValidationError):
        StaffInvitationResponse(**(invitation() | {"status": status}))


@pytest.mark.unit
def test_invalid_expiry():
    data = invitation()
    data["expires_at"] = data["created_at"]
    with pytest.raises(ValidationError):
        StaffInvitationResponse(**data)


@pytest.mark.unit
def test_summary():
    assert (
        StaffSummaryResponse(
            total_staff=3, active_staff=2, inactive_staff=1, pending_invitations=0
        ).total_staff
        == 3
    )
    with pytest.raises(ValidationError):
        StaffSummaryResponse(
            total_staff=4, active_staff=2, inactive_staff=1, pending_invitations=0
        )


@pytest.mark.unit
def test_audit():
    data = dict(
        id=uuid4(),
        restaurant_id=uuid4(),
        actor_user_id=uuid4(),
        target_membership_id=uuid4(),
        invitation_id=None,
        action="role_updated",
        previous_values={"role": "waiter"},
        new_values={"role": "manager"},
        created_at=datetime.now(UTC),
    )
    assert StaffAuditResponse(**data).new_values.role == "manager"
    with pytest.raises(ValidationError):
        StaffAuditResponse(**(data | {"target_membership_id": None}))
    with pytest.raises(ValidationError):
        StaffAuditValues.model_validate({"token": "secret"})


@pytest.mark.unit
@pytest.mark.parametrize(
    "model,constraint",
    [
        (StaffInvitation, "ck_staff_invitation_lifecycle"),
        (StaffAuditEvent, "ck_staff_audit_target"),
    ],
)
def test_postgresql_ddl(model, constraint):
    ddl = str(CreateTable(model.__table__).compile(dialect=postgresql.dialect()))
    assert constraint in ddl
    assert "REFERENCES restaurants" in ddl
