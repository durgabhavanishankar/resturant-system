from typing import Annotated
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

TableNumber = Annotated[int, Field(ge=1, le=999999)]
Capacity = Annotated[int, Field(ge=1, le=100)]
Label = Annotated[str, Field(min_length=1, max_length=100)]


class TableSchema(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", frozen=True, validate_default=True
    )


class TableLabels(TableSchema):
    table_name: Label | None = None
    section: Label | None = None

    @field_validator("table_name", "section", mode="before")
    @classmethod
    def clean_label(cls, value):
        if isinstance(value, str):
            if any(ord(c) < 32 or ord(c) == 127 for c in value):
                raise ValueError("Control characters are not permitted")
            return value.strip()
        return value


class TableCreate(TableLabels):
    table_number: TableNumber
    capacity: Capacity = 4


class TableUpdate(TableLabels):
    table_number: TableNumber | None = None
    capacity: Capacity | None = None

    @model_validator(mode="after")
    def validate_patch(self):
        if not self.model_fields_set:
            raise ValueError("At least one field is required")
        for field in ("table_number", "capacity"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class TableStatusUpdate(TableSchema):
    is_active: bool


class TableResponse(TableCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    restaurant_id: UUID
    is_active: bool
    qr_version: Annotated[int, Field(ge=1)]
    qr_rotated_at: AwareDatetime | None
    created_at: AwareDatetime
    updated_at: AwareDatetime


class TableBulkCreate(TableSchema):
    tables: Annotated[list[TableCreate], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def unique_numbers(self):
        numbers = [table.table_number for table in self.tables]
        if len(set(numbers)) != len(numbers):
            raise ValueError("Duplicate table numbers")
        return self
