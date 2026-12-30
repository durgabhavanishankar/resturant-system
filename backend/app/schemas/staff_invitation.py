"""Invitation contracts; never expose stored token hashes."""

from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.pagination import PaginatedResponse, PaginationQuery
from app.schemas.staff import AssignableRole

InvitationStatus = Literal["pending", "accepted", "revoked", "expired"]


class StaffInvitationResponse(BaseModel):
    model_config = ConfigDict(
        from_attributes=True, strict=True, extra="forbid", frozen=True
    )
    id: UUID
    restaurant_id: UUID
    email: str = Field(min_length=3, max_length=255)
    role: AssignableRole
    status: InvitationStatus
    invited_by: UUID
    accepted_by: UUID | None
    expires_at: AwareDatetime
    accepted_at: AwareDatetime | None
    revoked_at: AwareDatetime | None
    created_at: AwareDatetime
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def validate_lifecycle(self) -> Self:
        if self.expires_at <= self.created_at or self.updated_at < self.created_at:
            raise ValueError("Invalid invitation timestamps")
        if self.status == "accepted":
            valid = (
                self.accepted_by is not None
                and self.accepted_at is not None
                and self.revoked_at is None
            )
        elif self.status == "revoked":
            valid = (
                self.revoked_at is not None
                and self.accepted_by is None
                and self.accepted_at is None
            )
        else:
            valid = (
                self.accepted_by is None
                and self.accepted_at is None
                and self.revoked_at is None
            )
        if not valid:
            raise ValueError("Invalid invitation lifecycle")
        return self


class StaffInvitationIssued(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    invitation: StaffInvitationResponse
    token: str = Field(min_length=43, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class StaffInvitationListQuery(PaginationQuery):
    status: Literal["all", "pending", "accepted", "revoked", "expired"] = "all"


class StaffInvitationListResponse(PaginatedResponse[StaffInvitationResponse]):
    pass
