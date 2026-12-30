"""Pydantic schemas for restaurant management."""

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
    normalize_optional_text,
    validate_country_code,
    validate_currency_code,
    validate_email_address,
    validate_gstin,
    validate_logo_url,
    validate_phone_number,
    validate_restaurant_name,
    validate_timezone,
)

# ============================================================
# 1. RESTAURANT CREATE SCHEMA
# ============================================================


class RestaurantCreate(BaseModel):
    """Validate requests for creating a restaurant."""

    model_config = ConfigDict(
        extra="forbid",
        validate_default=True,
        strict=True,
    )

    # --------------------------------------------------------
    # BASIC RESTAURANT INFORMATION
    # --------------------------------------------------------

    name: str = Field(
        ...,
        min_length=2,
        max_length=150,
        description="Restaurant display name.",
        examples=["MVR Restaurant"],
    )

    description: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional restaurant description.",
    )

    # --------------------------------------------------------
    # CONTACT INFORMATION
    # --------------------------------------------------------

    email: str | None = Field(
        default=None,
        max_length=255,
        description="Restaurant contact email address.",
        examples=["restaurant@example.com"],
    )

    phone: str | None = Field(
        default=None,
        max_length=30,
        description="Restaurant phone number, normalized to E.164.",
        examples=["+919876543210"],
    )

    # --------------------------------------------------------
    # ADDRESS INFORMATION
    # --------------------------------------------------------

    address_line_1: str | None = Field(
        default=None,
        max_length=255,
    )

    address_line_2: str | None = Field(
        default=None,
        max_length=255,
    )

    city: str | None = Field(
        default=None,
        max_length=100,
    )

    state: str | None = Field(
        default=None,
        max_length=100,
    )

    postal_code: str | None = Field(
        default=None,
        max_length=20,
    )

    # --------------------------------------------------------
    # REGIONAL CONFIGURATION
    # --------------------------------------------------------

    country: str = Field(
        default="IN",
        min_length=2,
        max_length=2,
        description="ISO 3166-1 alpha-2 country code.",
    )

    currency: str = Field(
        default="INR",
        min_length=3,
        max_length=3,
        description="ISO 4217 currency code.",
    )

    timezone: str = Field(
        default="Asia/Kolkata",
        max_length=100,
        description="IANA timezone identifier.",
    )

    # --------------------------------------------------------
    # BUSINESS AND BRAND INFORMATION
    # --------------------------------------------------------

    gstin: str | None = Field(
        default=None,
        max_length=15,
        description="Optional Indian GSTIN.",
    )

    logo_url: str | None = Field(
        default=None,
        max_length=2083,
        description="Optional HTTP or HTTPS restaurant logo URL.",
    )

    # --------------------------------------------------------
    # RESTAURANT NAME VALIDATION
    # --------------------------------------------------------

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> str:
        """Normalize and validate the restaurant name."""

        return validate_restaurant_name(value)

    # --------------------------------------------------------
    # DESCRIPTION VALIDATION
    # --------------------------------------------------------

    @field_validator("description", mode="before")
    @classmethod
    def normalize_description(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize the optional restaurant description."""

        return normalize_optional_text(
            value,
            field_name="Description",
            max_length=2000,
        )

    # --------------------------------------------------------
    # CONTACT VALIDATION
    # --------------------------------------------------------

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize the optional contact email."""

        return validate_email_address(value)

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize phone input before regional validation."""

        return normalize_optional_text(
            value,
            field_name="Phone number",
            max_length=30,
        )

    # --------------------------------------------------------
    # ADDRESS VALIDATION
    # --------------------------------------------------------

    @field_validator(
        "address_line_1",
        "address_line_2",
        mode="before",
    )
    @classmethod
    def normalize_address(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize optional street address fields."""

        return normalize_optional_text(
            value,
            field_name="Address",
            max_length=255,
        )

    @field_validator("city", mode="before")
    @classmethod
    def normalize_city(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize the optional city."""

        return normalize_optional_text(
            value,
            field_name="City",
            max_length=100,
        )

    @field_validator("state", mode="before")
    @classmethod
    def normalize_state(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize the optional state or province."""

        return normalize_optional_text(
            value,
            field_name="State",
            max_length=100,
        )

    @field_validator("postal_code", mode="before")
    @classmethod
    def normalize_postal_code(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize the optional postal code."""

        return normalize_optional_text(
            value,
            field_name="Postal code",
            max_length=20,
        )

    # --------------------------------------------------------
    # REGIONAL VALIDATION
    # --------------------------------------------------------

    @field_validator("country", mode="before")
    @classmethod
    def normalize_country(cls, value: Any) -> str:
        """Validate and normalize the country code."""

        return validate_country_code(value)

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, value: Any) -> str:
        """Validate and normalize the currency code."""

        return validate_currency_code(value)

    @field_validator("timezone", mode="before")
    @classmethod
    def normalize_timezone(cls, value: Any) -> str:
        """Validate the IANA timezone."""

        return validate_timezone(value)

    # --------------------------------------------------------
    # BUSINESS INFORMATION VALIDATION
    # --------------------------------------------------------

    @field_validator("gstin", mode="before")
    @classmethod
    def normalize_gstin(
        cls,
        value: Any,
    ) -> str | None:
        """Validate the optional GSTIN format."""

        return validate_gstin(value)

    @field_validator("logo_url", mode="before")
    @classmethod
    def normalize_logo_url(
        cls,
        value: Any,
    ) -> str | None:
        """Validate the optional restaurant logo URL."""

        return validate_logo_url(value)

    # --------------------------------------------------------
    # CROSS-FIELD VALIDATION
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_contact_information(self) -> Self:
        """Normalize phone numbers using restaurant country."""

        if self.phone is not None:
            region = None if self.phone.startswith("+") else self.country

            self.phone = validate_phone_number(
                self.phone,
                region=region,
            )

        return self


# ============================================================
# 2. RESTAURANT UPDATE JSON SCHEMA REFINEMENT
# ============================================================


def refine_restaurant_update_json_schema(
    schema: dict[str, Any],
) -> None:
    """Align the update JSON Schema with runtime validation."""

    # Empty PATCH requests are not permitted.
    schema["minProperties"] = 1

    # These fields may be omitted but cannot explicitly be null.
    non_nullable_fields = (
        "name",
        "country",
        "currency",
        "timezone",
    )

    properties = schema["properties"]

    for field_name in non_nullable_fields:
        definition = properties[field_name]

        alternatives = definition.pop("anyOf")

        string_definition = next(
            item for item in alternatives if item.get("type") == "string"
        )

        # Preserve string constraints and remove nullability.
        definition.update(string_definition)

        # Remove the internal None default from API documentation.
        definition.pop("default", None)


# ============================================================
# 3. RESTAURANT UPDATE SCHEMA
# ============================================================


class RestaurantUpdate(BaseModel):
    """Validate partial restaurant update requests."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        validate_default=False,
        json_schema_extra=refine_restaurant_update_json_schema,
    )

    # --------------------------------------------------------
    # BASIC RESTAURANT INFORMATION
    # --------------------------------------------------------

    name: str | None = Field(
        default=None,
        min_length=2,
        max_length=150,
        description=("Restaurant display name. May be omitted but cannot be null."),
    )

    description: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional restaurant description.",
    )

    # --------------------------------------------------------
    # CONTACT INFORMATION
    # --------------------------------------------------------

    email: str | None = Field(
        default=None,
        max_length=255,
        description="Restaurant contact email address.",
    )

    phone: str | None = Field(
        default=None,
        max_length=30,
        description=(
            "Restaurant phone number. Supply an international "
            "dialing code or include the country field."
        ),
    )

    # --------------------------------------------------------
    # ADDRESS INFORMATION
    # --------------------------------------------------------

    address_line_1: str | None = Field(
        default=None,
        max_length=255,
    )

    address_line_2: str | None = Field(
        default=None,
        max_length=255,
    )

    city: str | None = Field(
        default=None,
        max_length=100,
    )

    state: str | None = Field(
        default=None,
        max_length=100,
    )

    postal_code: str | None = Field(
        default=None,
        max_length=20,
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
    # BUSINESS AND BRAND INFORMATION
    # --------------------------------------------------------

    gstin: str | None = Field(
        default=None,
        max_length=15,
        description="Optional Indian GSTIN.",
    )

    logo_url: str | None = Field(
        default=None,
        max_length=2083,
        description="Optional HTTP or HTTPS restaurant logo URL.",
    )

    # --------------------------------------------------------
    # RESTAURANT NAME VALIDATION
    # --------------------------------------------------------

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> str:
        """Validate a supplied restaurant name."""

        if value is None:
            raise ValueError("Restaurant name cannot be null.")

        return validate_restaurant_name(value)

    # --------------------------------------------------------
    # DESCRIPTION VALIDATION
    # --------------------------------------------------------

    @field_validator("description", mode="before")
    @classmethod
    def normalize_description(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize a supplied description."""

        return normalize_optional_text(
            value,
            field_name="Description",
            max_length=2000,
        )

    # --------------------------------------------------------
    # CONTACT VALIDATION
    # --------------------------------------------------------

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(
        cls,
        value: Any,
    ) -> str | None:
        """Validate a supplied email address."""

        return validate_email_address(value)

    @field_validator("phone", mode="before")
    @classmethod
    def normalize_phone(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize phone input before regional validation."""

        return normalize_optional_text(
            value,
            field_name="Phone number",
            max_length=30,
        )

    # --------------------------------------------------------
    # ADDRESS VALIDATION
    # --------------------------------------------------------

    @field_validator(
        "address_line_1",
        "address_line_2",
        mode="before",
    )
    @classmethod
    def normalize_address(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize supplied address fields."""

        return normalize_optional_text(
            value,
            field_name="Address",
            max_length=255,
        )

    @field_validator("city", mode="before")
    @classmethod
    def normalize_city(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize a supplied city."""

        return normalize_optional_text(
            value,
            field_name="City",
            max_length=100,
        )

    @field_validator("state", mode="before")
    @classmethod
    def normalize_state(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize a supplied state."""

        return normalize_optional_text(
            value,
            field_name="State",
            max_length=100,
        )

    @field_validator("postal_code", mode="before")
    @classmethod
    def normalize_postal_code(
        cls,
        value: Any,
    ) -> str | None:
        """Normalize a supplied postal code."""

        return normalize_optional_text(
            value,
            field_name="Postal code",
            max_length=20,
        )

    # --------------------------------------------------------
    # REGIONAL VALIDATION
    # --------------------------------------------------------

    @field_validator("country", mode="before")
    @classmethod
    def normalize_country(cls, value: Any) -> str:
        """Validate a supplied country code."""

        if value is None:
            raise ValueError("Country cannot be null.")

        return validate_country_code(value)

    @field_validator("currency", mode="before")
    @classmethod
    def normalize_currency(cls, value: Any) -> str:
        """Validate a supplied currency code."""

        if value is None:
            raise ValueError("Currency cannot be null.")

        return validate_currency_code(value)

    @field_validator("timezone", mode="before")
    @classmethod
    def normalize_timezone(cls, value: Any) -> str:
        """Validate a supplied timezone."""

        if value is None:
            raise ValueError("Timezone cannot be null.")

        return validate_timezone(value)

    # --------------------------------------------------------
    # BUSINESS INFORMATION VALIDATION
    # --------------------------------------------------------

    @field_validator("gstin", mode="before")
    @classmethod
    def normalize_gstin(
        cls,
        value: Any,
    ) -> str | None:
        """Validate a supplied GSTIN."""

        return validate_gstin(value)

    @field_validator("logo_url", mode="before")
    @classmethod
    def normalize_logo_url(
        cls,
        value: Any,
    ) -> str | None:
        """Validate a supplied restaurant logo URL."""

        return validate_logo_url(value)

    # --------------------------------------------------------
    # CROSS-FIELD VALIDATION
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_update_request(self) -> Self:
        """Reject empty updates and normalize supplied phone."""

        if not self.model_fields_set:
            raise ValueError("At least one restaurant field must be supplied.")

        if "phone" in self.model_fields_set and self.phone is not None:
            region = None

            if not self.phone.startswith("+"):
                if self.country is None:
                    raise ValueError(
                        "Country is required when updating a phone "
                        "number without an international dialing code."
                    )

                region = self.country

            self.phone = validate_phone_number(
                self.phone,
                region=region,
            )

        return self

    # --------------------------------------------------------
    # UPDATE PAYLOAD EXTRACTION
    # --------------------------------------------------------

    def to_update_dict(self) -> dict[str, Any]:
        """Return only explicitly supplied update fields."""

        return self.model_dump(
            mode="python",
            exclude_unset=True,
        )


# ============================================================
# 4. RESTAURANT RESPONSE SCHEMA
# ============================================================


class RestaurantResponse(BaseModel):
    """Serialize restaurant records into API responses."""

    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        strict=True,
        frozen=True,
        revalidate_instances="always",
    )

    # --------------------------------------------------------
    # RESTAURANT IDENTITY
    # --------------------------------------------------------

    id: UUID = Field(
        description="Unique restaurant identifier.",
    )

    name: str = Field(
        min_length=2,
        max_length=200,
        description="Restaurant display name.",
    )

    slug: str = Field(
        min_length=1,
        max_length=120,
        pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$",
        description="Unique URL-friendly restaurant identifier.",
    )

    description: str | None = Field(
        description="Optional restaurant description.",
    )

    # --------------------------------------------------------
    # CONTACT INFORMATION
    # --------------------------------------------------------

    email: str | None = Field(
        max_length=255,
        description="Restaurant contact email address.",
    )

    phone: str | None = Field(
        max_length=30,
        description="Restaurant contact phone number.",
    )

    # --------------------------------------------------------
    # ADDRESS INFORMATION
    # --------------------------------------------------------

    address_line_1: str | None = Field(
        max_length=255,
        description="Primary street address.",
    )

    address_line_2: str | None = Field(
        max_length=255,
        description="Additional street address.",
    )

    city: str | None = Field(
        max_length=100,
        description="Restaurant city.",
    )

    state: str | None = Field(
        max_length=100,
        description="Restaurant state or province.",
    )

    postal_code: str | None = Field(
        max_length=20,
        description="Restaurant postal code.",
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
    # BUSINESS AND BRAND INFORMATION
    # --------------------------------------------------------

    gstin: str | None = Field(
        max_length=15,
        description="Optional Indian GSTIN.",
    )

    logo_url: str | None = Field(
        description="Optional restaurant logo URL.",
    )

    # --------------------------------------------------------
    # RESTAURANT STATUS
    # --------------------------------------------------------

    is_active: bool = Field(
        description="Whether the restaurant is active.",
    )

    # --------------------------------------------------------
    # AUDIT TIMESTAMPS
    # --------------------------------------------------------

    created_at: AwareDatetime = Field(
        description="Restaurant creation timestamp.",
    )

    updated_at: AwareDatetime = Field(
        description="Restaurant last modification timestamp.",
    )

    # --------------------------------------------------------
    # TIMESTAMP VALIDATION
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_timestamps(self) -> Self:
        """Ensure modification time is not before creation."""

        if self.updated_at < self.created_at:
            raise ValueError(
                "Updated timestamp cannot be earlier than created timestamp."
            )

        return self
