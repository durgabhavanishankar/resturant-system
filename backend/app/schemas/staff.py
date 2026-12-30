"""Validated staff mutation and invitation requests."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

AssignableRole = Literal["admin", "manager", "waiter", "kitchen", "cashier", "staff"]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]


class StaffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class StaffProfileUpdate(StaffRequest):
    full_name: Name

    @field_validator("full_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Invalid name characters")
        return value


class StaffRoleUpdate(StaffRequest):
    role: AssignableRole


class StaffStatusUpdate(StaffRequest):
    is_active: bool


class StaffInvitationCreate(StaffRequest):
    email: EmailStr = Field(max_length=255)
    role: AssignableRole


class StaffInvitationAccept(StaffProfileUpdate):
    token: Annotated[
        str,
        StringConstraints(min_length=43, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"),
    ]
