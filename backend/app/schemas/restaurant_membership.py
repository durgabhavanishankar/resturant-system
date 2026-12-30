"""Restaurant membership response schemas."""

from typing import Any, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.db.models import StaffRole


class RestaurantMembershipResponse(BaseModel):
    """Membership information for the authenticated user."""

    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    id: UUID = Field(
        description="Unique staff membership identifier.",
    )

    restaurant_id: UUID = Field(
        description="Restaurant associated with the membership.",
    )

    user_id: UUID = Field(
        description="Authenticated user's identifier.",
    )

    role: StaffRole = Field(
        description="Assigned restaurant membership role.",
    )

    full_name: str = Field(
        min_length=1,
        max_length=150,
        description="Staff member's display name.",
    )

    is_active: bool = Field(
        description="Whether the membership is active.",
    )

    created_at: AwareDatetime = Field(
        description="Membership creation timestamp.",
    )

    updated_at: AwareDatetime = Field(
        description="Most recent membership update timestamp.",
    )

    @field_validator("role", mode="before")
    @classmethod
    def validate_role(cls, value: Any) -> StaffRole:
        """Accept the existing role enum or its stored string."""

        if isinstance(value, StaffRole):
            return value

        if type(value) is not str:
            raise ValueError("Membership role must be a valid role string.")

        try:
            return StaffRole(value)

        except ValueError as exc:
            raise ValueError("Unsupported restaurant membership role.") from exc

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        """Reject blank names and ASCII control characters."""

        if not value.strip():
            raise ValueError("Membership name must not be blank.")

        if any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError(
                "Membership name must not contain ASCII control characters."
            )

        return value

    @model_validator(mode="after")
    def validate_timestamps(self) -> Self:
        """Ensure membership timestamps are chronological."""

        if self.updated_at < self.created_at:
            raise ValueError(
                "Membership update timestamp cannot precede its creation timestamp."
            )

        return self

    def to_response_dict(self) -> dict[str, Any]:
        """Return JSON-compatible membership information."""

        return self.model_dump(mode="json")
