from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1, le=2147483646, strict=True)


class Selection(Version):
    menu_item_id: UUID
    variant_id: UUID | None = None
    option_ids: list[UUID] = Field(default_factory=list, max_length=100)
    quantity: int = Field(ge=1, le=100, strict=True)
    special_instructions: str | None = Field(default=None, max_length=500)

    @field_validator("option_ids")
    @classmethod
    def unique_options(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Duplicate options")
        return value


class Quantity(Version):
    quantity: int = Field(ge=1, le=100, strict=True)
