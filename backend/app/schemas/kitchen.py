from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StationCreate(StrictBody):
    name: Name


class StationUpdate(StrictBody):
    name: Name


class AssignmentCreate(StrictBody):
    station_id: UUID
    menu_item_id: UUID | None = None
    category_id: UUID | None = None

    @model_validator(mode="after")
    def target(self):
        if (self.menu_item_id is None) == (self.category_id is None):
            raise ValueError("Exactly one routing target is required")
        return self


class AssignmentUpdate(StrictBody):
    station_id: UUID


class SettingsUpdate(StrictBody):
    default_station_id: UUID | None = None
    target_minutes: Annotated[int, Field(strict=True, ge=1, le=1440)] = 20
