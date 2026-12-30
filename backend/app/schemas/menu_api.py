from typing import Annotated
from uuid import UUID

from pydantic import BeforeValidator, Field, model_validator

from app.schemas.menu import MenuItemCreate as FoundationItemCreate
from app.schemas.menu import MenuSchema


class QuoteRequest(MenuSchema):
    variant_id: UUID | None = None
    option_ids: Annotated[list[UUID], Field(max_length=100)] = Field(
        default_factory=list
    )
    quantity: Annotated[int, Field(ge=1, le=100)] = 1

    @model_validator(mode="after")
    def unique_options(self):
        if len(set(self.option_ids)) != len(self.option_ids):
            raise ValueError("Duplicate add-on options")
        return self


def parse_uuid(value):
    return UUID(value) if isinstance(value, str) else value


ApiUUID = Annotated[UUID, BeforeValidator(parse_uuid)]


class MenuItemCreate(FoundationItemCreate):
    category_id: ApiUUID


class QuoteRequest(QuoteRequest):
    variant_id: ApiUUID | None = None
    option_ids: Annotated[list[ApiUUID], Field(max_length=100)] = Field(
        default_factory=list
    )
