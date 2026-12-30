from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StaffSummaryResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    total_staff: int = Field(ge=0)
    active_staff: int = Field(ge=0)
    inactive_staff: int = Field(ge=0)
    pending_invitations: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        if self.total_staff != self.active_staff + self.inactive_staff:
            raise ValueError("Staff totals do not match")
        return self
