"""Generic successful API response envelopes."""

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    """Typed successful API response."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    status: Literal["success"] = "success"

    message: str = Field(
        ...,
        min_length=1,
        max_length=300,
    )

    data: T
