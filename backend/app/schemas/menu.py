from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


def clean_text(value):
    if isinstance(value, str):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Control characters are not permitted")
        return value.strip()
    return value


def money(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError("Use a decimal string or integer")
    try:
        amount = Decimal(value)
        if not amount.is_finite() or not 0 <= amount <= Decimal("9999999999.99"):
            raise ValueError("Price outside supported range")
        rounded = amount.quantize(Decimal("0.01"))
        if rounded != amount:
            raise ValueError("Price must have at most two decimal places")
        return rounded
    except InvalidOperation as exc:
        raise ValueError("Invalid price") from exc


Name = Annotated[
    str, StringConstraints(min_length=1, max_length=120), BeforeValidator(clean_text)
]
ItemName = Annotated[
    str, StringConstraints(min_length=1, max_length=200), BeforeValidator(clean_text)
]
Notes = Annotated[str, StringConstraints(max_length=4000), BeforeValidator(clean_text)]
Price = Annotated[Decimal, BeforeValidator(money)]
SortOrder = Annotated[int, Field(ge=0, le=999999)]


class MenuSchema(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", frozen=True, validate_default=True
    )


class MenuEntity(MenuSchema):
    sort_order: SortOrder = 0
    is_active: bool = True


class MenuCategoryCreate(MenuEntity):
    name: Name
    description: Notes | None = None


class MenuItemCreate(MenuEntity):
    category_id: UUID
    name: ItemName
    description: Notes | None = None
    price: Price
    is_available: bool = True
    dietary_type: Literal[
        "unspecified", "vegetarian", "non_vegetarian", "vegan", "eggetarian"
    ] = "unspecified"
    allergen_notes: Notes | None = None


class MenuVariantCreate(MenuEntity):
    name: Name
    price: Price
    is_available: bool = True


class MenuAddonGroupCreate(MenuEntity):
    name: Name
    min_selections: Annotated[int, Field(ge=0, le=100)] = 0
    max_selections: Annotated[int, Field(ge=1, le=100)] = 1

    @model_validator(mode="after")
    def selection_bounds(self):
        if self.min_selections > self.max_selections:
            raise ValueError("Minimum exceeds maximum")
        return self


class MenuAddonOptionCreate(MenuEntity):
    name: Name
    price: Price = Decimal("0.00")
    is_available: bool = True


class MenuImageCreate(MenuEntity):
    storage_path: Annotated[
        str,
        StringConstraints(min_length=1, max_length=500),
        BeforeValidator(clean_text),
    ]
    alt_text: (
        Annotated[str, StringConstraints(max_length=200), BeforeValidator(clean_text)]
        | None
    ) = None


class MenuAvailabilityUpdate(MenuSchema):
    is_available: bool
