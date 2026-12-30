"""Restaurant management dashboard summary schemas."""

from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)


class RestaurantSummaryResponse(BaseModel):
    """Restaurant counts within the authorized user scope."""

    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    total_restaurants: int = Field(
        ge=0,
        strict=True,
        description=("Total restaurants accessible to the authenticated user."),
    )

    active_restaurants: int = Field(
        ge=0,
        strict=True,
        description="Number of accessible active restaurants.",
    )

    inactive_restaurants: int = Field(
        ge=0,
        strict=True,
        description="Number of accessible inactive restaurants.",
    )

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        """Ensure the summary counts are internally consistent."""

        if self.total_restaurants != (
            self.active_restaurants + self.inactive_restaurants
        ):
            raise ValueError(
                "Total restaurants must equal the sum of "
                "active and inactive restaurants."
            )

        return self

    @classmethod
    def from_counts(
        cls,
        *,
        active: int,
        inactive: int,
    ) -> Self:
        """Construct a summary from validated status counts."""

        if type(active) is not int:
            raise ValueError("Active restaurant count must be an integer.")

        if type(inactive) is not int:
            raise ValueError("Inactive restaurant count must be an integer.")

        return cls(
            total_restaurants=active + inactive,
            active_restaurants=active,
            inactive_restaurants=inactive,
        )

    @property
    def has_restaurants(self) -> bool:
        """Return whether the user has accessible restaurants."""

        return self.total_restaurants > 0

    @property
    def has_active_restaurants(self) -> bool:
        """Return whether an accessible restaurant is active."""

        return self.active_restaurants > 0

    def to_response_dict(self) -> dict[str, int]:
        """Return the dashboard summary response payload."""

        return self.model_dump(mode="json")
