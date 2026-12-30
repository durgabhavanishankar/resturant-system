"""Pydantic schemas for restaurant settings and taxation."""

from decimal import Decimal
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

from app.schemas.validators import (
    validate_country_code,
    validate_currency_code,
    validate_gstin,
    validate_tax_rate,
    validate_timezone,
)

# ============================================================
# 1. RESTAURANT SETTINGS RESPONSE SCHEMA
# ============================================================


class RestaurantSettingsResponse(BaseModel):
    """Serialize persisted restaurant settings."""

    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        strict=True,
        frozen=True,
    )

    # --------------------------------------------------------
    # RESTAURANT IDENTITY
    # --------------------------------------------------------

    id: UUID = Field(
        description="Unique restaurant identifier.",
    )

    # --------------------------------------------------------
    # REGIONAL CONFIGURATION
    # --------------------------------------------------------

    country: str = Field(
        min_length=2,
        max_length=2,
        pattern=r"^[A-Z]{2}$",
        description="ISO 3166-1 alpha-2 country code.",
    )

    currency: str = Field(
        min_length=3,
        max_length=3,
        pattern=r"^[A-Z]{3}$",
        description="ISO 4217 currency code.",
    )

    timezone: str = Field(
        min_length=1,
        max_length=100,
        description="IANA timezone identifier.",
    )

    # --------------------------------------------------------
    # BUSINESS REGISTRATION
    # --------------------------------------------------------

    gstin: str | None = Field(
        max_length=15,
        description="Optional Indian GSTIN.",
    )

    # --------------------------------------------------------
    # TAXATION CONFIGURATION
    # --------------------------------------------------------

    tax_enabled: bool = Field(
        description=("Whether taxation is enabled for the restaurant."),
    )

    tax_rate: Decimal = Field(
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
        max_digits=5,
        decimal_places=2,
        allow_inf_nan=False,
        description=(
            "Configured tax percentage between 0 and 100, "
            "serialized as a decimal string."
        ),
    )

    # --------------------------------------------------------
    # AUDIT TIMESTAMP
    # --------------------------------------------------------

    updated_at: AwareDatetime = Field(
        description="Restaurant last modification timestamp.",
    )

    # --------------------------------------------------------
    # TAX RATE NORMALIZATION
    # --------------------------------------------------------

    @field_validator("tax_rate", mode="after")
    @classmethod
    def normalize_tax_rate(
        cls,
        value: Decimal,
    ) -> Decimal:
        """Normalize a validated tax rate to two decimal places."""

        return validate_tax_rate(value)


# ============================================================
# 2. SETTINGS UPDATE JSON SCHEMA REFINEMENT
# ============================================================


def refine_restaurant_settings_update_json_schema(
    schema: dict[str, Any],
) -> None:
    """Align settings JSON Schema with runtime validation."""

    # Empty PATCH requests are not permitted.
    schema["minProperties"] = 1

    # These fields may be omitted but cannot explicitly be null.
    non_nullable_fields = (
        "country",
        "currency",
        "timezone",
        "tax_enabled",
        "tax_rate",
    )

    properties = schema["properties"]

    for field_name in non_nullable_fields:
        definition = properties[field_name]

        alternatives = definition.pop("anyOf")

        non_null_alternatives = [
            item for item in alternatives if item.get("type") != "null"
        ]

        if len(non_null_alternatives) == 1:
            definition.update(non_null_alternatives[0])
        else:
            definition["anyOf"] = non_null_alternatives

        # Remove the internal None default from API documentation.
        definition.pop("default", None)


# ============================================================
# 3. RESTAURANT SETTINGS UPDATE SCHEMA
# ============================================================


class RestaurantSettingsUpdate(BaseModel):
    """Validate partial restaurant settings update requests."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        validate_default=False,
        json_schema_extra=(refine_restaurant_settings_update_json_schema),
    )

    # --------------------------------------------------------
    # REGIONAL CONFIGURATION
    # --------------------------------------------------------

    country: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description=(
            "ISO 3166-1 alpha-2 country code. May be omitted but cannot be null."
        ),
    )

    currency: str | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        description=("ISO 4217 currency code. May be omitted but cannot be null."),
    )

    timezone: str | None = Field(
        default=None,
        max_length=100,
        description=("IANA timezone identifier. May be omitted but cannot be null."),
    )

    # --------------------------------------------------------
    # BUSINESS REGISTRATION
    # --------------------------------------------------------

    gstin: str | None = Field(
        default=None,
        max_length=15,
        description=(
            "Optional Indian GSTIN. Supply null to remove the existing GSTIN."
        ),
    )

    # --------------------------------------------------------
    # TAXATION CONFIGURATION
    # --------------------------------------------------------

    tax_enabled: bool | None = Field(
        default=None,
        description=("Enable or disable taxation. May be omitted but cannot be null."),
    )

    tax_rate: Decimal | None = Field(
        default=None,
        ge=Decimal("0.00"),
        le=Decimal("100.00"),
        max_digits=5,
        decimal_places=2,
        allow_inf_nan=False,
        description=(
            "Configured tax percentage between 0 and 100. "
            "Accepts a decimal string or number with at most "
            "two significant decimal places. "
            "May be omitted but cannot be null."
        ),
        examples=["0.00", "5.00", "18.00"],
    )

    # --------------------------------------------------------
    # COUNTRY VALIDATION
    # --------------------------------------------------------

    @field_validator("country", mode="before")
    @classmethod
    def normalize_country(cls, value: Any) -> str:
        """Validate and normalize a supplied country code."""

        if value is None:
            raise ValueError("Country cannot be null.")

        return validate_country_code(value)

    # --------------------------------------------------------
    # CURRENCY VALIDATION
    # --------------------------------------------------------

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, value: Any) -> str:
        """Validate and normalize a supplied currency code."""

        if value is None:
            raise ValueError("Currency cannot be null.")

        return validate_currency_code(value)

    # --------------------------------------------------------
    # TIMEZONE VALIDATION
    # --------------------------------------------------------

    @field_validator("timezone", mode="before")
    @classmethod
    def normalize_timezone(cls, value: Any) -> str:
        """Validate a supplied IANA timezone."""

        if value is None:
            raise ValueError("Timezone cannot be null.")

        return validate_timezone(value)

    # --------------------------------------------------------
    # GSTIN VALIDATION
    # --------------------------------------------------------

    @field_validator("gstin", mode="before")
    @classmethod
    def normalize_gstin(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize a supplied GSTIN or clear its value."""

        return validate_gstin(value)

    # --------------------------------------------------------
    # TAX STATUS VALIDATION
    # --------------------------------------------------------

    @field_validator("tax_enabled", mode="before")
    @classmethod
    def validate_tax_enabled(cls, value: Any) -> bool:
        """Require an actual Boolean taxation status."""

        if value is None:
            raise ValueError("Tax enabled cannot be null.")

        if not isinstance(value, bool):
            raise ValueError("Tax enabled must be a boolean.")

        return value

    # --------------------------------------------------------
    # TAX RATE VALIDATION
    # --------------------------------------------------------

    @field_validator("tax_rate", mode="before")
    @classmethod
    def normalize_tax_rate(cls, value: Any) -> Decimal:
        """Validate and normalize a supplied tax percentage."""

        if value is None:
            raise ValueError("Tax rate cannot be null.")

        return validate_tax_rate(value)

    # --------------------------------------------------------
    # CROSS-FIELD VALIDATION
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_update_request(self) -> Self:
        """Reject empty settings update requests."""

        if not self.model_fields_set:
            raise ValueError("At least one restaurant settings field must be supplied.")

        return self

    # --------------------------------------------------------
    # UPDATE PAYLOAD EXTRACTION
    # --------------------------------------------------------

    def to_update_dict(self) -> dict[str, Any]:
        """Return only explicitly supplied settings fields."""

        return self.model_dump(
            mode="python",
            exclude_unset=True,
        )


# ============================================================
# 4. RESTAURANT STATUS UPDATE SCHEMA
# ============================================================


class RestaurantStatusUpdate(BaseModel):
    """Validate restaurant activation and deactivation requests."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
    )

    # --------------------------------------------------------
    # RESTAURANT ACTIVATION STATUS
    # --------------------------------------------------------

    is_active: bool = Field(
        ...,
        strict=True,
        description=(
            "Activate or deactivate the restaurant. "
            "True activates the restaurant. "
            "False deactivates the restaurant."
        ),
        examples=[True, False],
    )

    # --------------------------------------------------------
    # UPDATE PAYLOAD EXTRACTION
    # --------------------------------------------------------

    def to_update_dict(self) -> dict[str, bool]:
        """Return the validated restaurant activation status."""

        return {
            "is_active": self.is_active,
        }
