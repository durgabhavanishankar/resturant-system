"""Restaurant onboarding request schema."""

from pydantic import Field, field_validator

from app.schemas.restaurant import RestaurantCreate


class RestaurantOnboardingRequest(RestaurantCreate):
    """Restaurant creation with initial owner display name."""

    owner_name: str = Field(
        ...,
        min_length=1,
        max_length=150,
        description="Display name of the authenticated owner.",
    )

    @field_validator("owner_name", mode="before")
    @classmethod
    def normalize_owner_name(cls, value: object) -> str:
        """Validate and normalize the owner display name."""

        if not isinstance(value, str):
            raise ValueError("Owner name must be a string.")

        normalized = value.strip()

        if any(
            ord(character) < 32 or ord(character) == 127 for character in normalized
        ):
            raise ValueError("Owner name contains invalid characters.")

        return normalized

    def to_restaurant_create(self) -> RestaurantCreate:
        """Extract the existing restaurant creation schema."""

        return RestaurantCreate.model_validate(
            self.model_dump(
                mode="python",
                exclude={"owner_name"},
            )
        )
