from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator

from app.schemas.pagination import PaginatedResponse, PaginationQuery


class StaffAuditValues(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    full_name: str | None = None
    role: (
        Literal["admin", "manager", "waiter", "kitchen", "cashier", "staff"] | None
    ) = None
    is_active: bool | None = None
    status: Literal["pending", "accepted", "revoked", "expired"] | None = None


class StaffAuditResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, strict=True, extra="forbid", frozen=True
    )
    id: UUID
    restaurant_id: UUID
    actor_user_id: UUID
    target_membership_id: UUID | None
    invitation_id: UUID | None
    action: Literal[
        "invited",
        "invitation_revoked",
        "invitation_rotated",
        "invitation_accepted",
        "profile_updated",
        "role_updated",
        "status_updated",
    ]
    previous_values: StaffAuditValues | None
    new_values: StaffAuditValues | None
    created_at: AwareDatetime

    @model_validator(mode="after")
    def validate_target(self) -> Self:
        if self.target_membership_id is None and self.invitation_id is None:
            raise ValueError("Audit target required")
        return self


class StaffAuditListQuery(PaginationQuery):
    pass


class StaffAuditListResponse(PaginatedResponse[StaffAuditResponse]):
    pass
