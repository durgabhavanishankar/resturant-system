"""Reusable pagination schemas for RestaurantOS."""

import re
from typing import Annotated, Any, Generic, Self, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    field_validator,
    model_validator,
)
from pydantic_core import core_schema

# ============================================================
# Pagination configuration
# ============================================================

DEFAULT_PAGE = 1
MIN_PAGE = 1
MAX_PAGE = 10_000

DEFAULT_LIMIT = 20
MIN_LIMIT = 1
MAX_LIMIT = 100

MAX_OFFSET = (MAX_PAGE - 1) * MAX_LIMIT
MAX_END_OFFSET = MAX_PAGE * MAX_LIMIT

POSITIVE_INTEGER_PATTERN = r"[1-9][0-9]*"

POSITIVE_INTEGER_REGEX = re.compile(POSITIVE_INTEGER_PATTERN)


# ============================================================
# Shared pagination validation
# ============================================================


def normalize_pagination_integer(
    value: Any,
    *,
    field_name: str,
    minimum: int,
    maximum: int,
) -> int:
    """Normalize a native integer or canonical HTTP integer string.

    Reject booleans, floating-point values, malformed numeric
    strings, null values and unsupported input types.
    """

    if type(value) is int:
        normalized = value

    elif isinstance(value, str):
        if len(value) > len(str(maximum)):
            raise ValueError(
                f"{field_name} exceeds the maximum supported integer length."
            )

        if POSITIVE_INTEGER_REGEX.fullmatch(value) is None:
            raise ValueError(
                f"{field_name} must be a canonical positive ASCII integer."
            )

        normalized = int(value)

    else:
        raise ValueError(
            f"{field_name} must be an integer or a canonical integer string."
        )

    if normalized < minimum:
        raise ValueError(f"{field_name} must be at least {minimum}.")

    if normalized > maximum:
        raise ValueError(f"{field_name} must not exceed {maximum}.")

    return normalized


# ============================================================
# Pagination query schema
# ============================================================


class PaginationQuery(BaseModel):
    """Validated pagination parameters for listing endpoints."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    page: int = Field(
        default=DEFAULT_PAGE,
        strict=True,
        ge=MIN_PAGE,
        le=MAX_PAGE,
        description=("Requested page number. Page numbering starts at 1."),
        examples=[1, 2, 10],
    )

    limit: int = Field(
        default=DEFAULT_LIMIT,
        strict=True,
        ge=MIN_LIMIT,
        le=MAX_LIMIT,
        description=("Maximum number of records returned per page."),
        examples=[10, 20, 50, 100],
    )

    # --------------------------------------------------------
    # Field validation
    # --------------------------------------------------------

    @field_validator("page", mode="before")
    @classmethod
    def validate_page(cls, value: Any) -> int:
        """Validate and normalize the requested page."""

        return normalize_pagination_integer(
            value,
            field_name="page",
            minimum=MIN_PAGE,
            maximum=MAX_PAGE,
        )

    @field_validator("limit", mode="before")
    @classmethod
    def validate_limit(cls, value: Any) -> int:
        """Validate and normalize the requested page size."""

        return normalize_pagination_integer(
            value,
            field_name="limit",
            minimum=MIN_LIMIT,
            maximum=MAX_LIMIT,
        )

    # --------------------------------------------------------
    # Pagination calculations
    # --------------------------------------------------------

    @property
    def offset(self) -> int:
        """Return the zero-based database record offset."""

        return (self.page - 1) * self.limit

    @property
    def end_offset(self) -> int:
        """Return the exclusive end offset."""

        return self.offset + self.limit

    # --------------------------------------------------------
    # Serialization
    # --------------------------------------------------------

    def to_query_dict(self) -> dict[str, int]:
        """Return normalized pagination query parameters."""

        return {
            "page": self.page,
            "limit": self.limit,
        }


# ============================================================
# Pagination metadata calculation
# ============================================================


def calculate_total_pages(
    total: int,
    limit: int,
) -> int:
    """Calculate total pages using exact integer arithmetic."""

    if type(total) is not int:
        raise ValueError("Total must be an integer.")

    if total < 0:
        raise ValueError("Total must not be negative.")

    if type(limit) is not int:
        raise ValueError("Limit must be an integer.")

    if not MIN_LIMIT <= limit <= MAX_LIMIT:
        raise ValueError(f"Limit must be between {MIN_LIMIT} and {MAX_LIMIT}.")

    return (total + limit - 1) // limit


# ============================================================
# Pagination metadata schema
# ============================================================


class PaginationMeta(BaseModel):
    """Validated metadata for a paginated result dataset.

    The total represents the number of records matching
    the authorized and filtered dataset before pagination.

    All metadata fields must be internally consistent.
    """

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    # --------------------------------------------------------
    # Required metadata fields
    # --------------------------------------------------------

    page: int = Field(
        ...,
        strict=True,
        ge=MIN_PAGE,
        le=MAX_PAGE,
        description="Requested page number.",
        examples=[1, 2, 5],
    )

    limit: int = Field(
        ...,
        strict=True,
        ge=MIN_LIMIT,
        le=MAX_LIMIT,
        description="Requested maximum records per page.",
        examples=[10, 20, 50, 100],
    )

    total: int = Field(
        ...,
        strict=True,
        ge=0,
        description=("Total matching authorized records before pagination."),
        examples=[0, 95, 1000],
    )

    total_pages: int = Field(
        ...,
        strict=True,
        ge=0,
        description=("Total populated pages calculated from total and limit."),
        examples=[0, 1, 5],
    )

    has_next: bool = Field(
        ...,
        strict=True,
        description=(
            "Whether another populated page exists within the supported page range."
        ),
    )

    has_previous: bool = Field(
        ...,
        strict=True,
        description=("Whether at least one earlier populated page exists."),
    )

    # --------------------------------------------------------
    # Metadata consistency validation
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_consistency(self) -> Self:
        """Reject contradictory pagination metadata."""

        expected_total_pages = calculate_total_pages(
            self.total,
            self.limit,
        )

        if self.total_pages != expected_total_pages:
            raise ValueError("total_pages is inconsistent with total and limit.")

        expected_has_next = self.page < expected_total_pages and self.page < MAX_PAGE

        if self.has_next is not expected_has_next:
            raise ValueError("has_next is inconsistent with the pagination state.")

        expected_has_previous = self.total > 0 and self.page > MIN_PAGE

        if self.has_previous is not expected_has_previous:
            raise ValueError("has_previous is inconsistent with the pagination state.")

        return self

    # --------------------------------------------------------
    # Factory method
    # --------------------------------------------------------

    @classmethod
    def from_query(
        cls,
        query: PaginationQuery,
        total: int,
    ) -> Self:
        """Construct consistent metadata from a query."""

        if not isinstance(query, PaginationQuery):
            raise ValueError("Query must be a PaginationQuery instance.")

        validated_query = PaginationQuery.model_validate(
            {
                "page": query.page,
                "limit": query.limit,
            }
        )

        total_pages = calculate_total_pages(
            total,
            validated_query.limit,
        )

        return cls(
            page=validated_query.page,
            limit=validated_query.limit,
            total=total,
            total_pages=total_pages,
            has_next=(
                validated_query.page < total_pages and validated_query.page < MAX_PAGE
            ),
            has_previous=(total > 0 and validated_query.page > MIN_PAGE),
        )

    # --------------------------------------------------------
    # Calculated pagination properties
    # --------------------------------------------------------

    @property
    def offset(self) -> int:
        """Return the starting record offset."""

        return (self.page - 1) * self.limit

    @property
    def end_offset(self) -> int:
        """Return the exclusive requested end offset."""

        return self.page * self.limit

    @property
    def expected_item_count(self) -> int:
        """Return the expected records on this page."""

        return max(
            0,
            min(
                self.limit,
                self.total - self.offset,
            ),
        )

    @property
    def is_empty(self) -> bool:
        """Return whether the matching dataset is empty."""

        return self.total == 0

    @property
    def is_out_of_range(self) -> bool:
        """Return whether the requested page is out of range.

        Page 1 remains the canonical empty dataset page.
        """

        return self.page > max(
            MIN_PAGE,
            self.total_pages,
        )

    # --------------------------------------------------------
    # Serialization
    # --------------------------------------------------------

    def to_meta_dict(
        self,
    ) -> dict[str, int | bool]:
        """Return the public pagination metadata fields."""

        return {
            "page": self.page,
            "limit": self.limit,
            "total": self.total,
            "total_pages": self.total_pages,
            "has_next": self.has_next,
            "has_previous": self.has_previous,
        }


# ============================================================
# Generic pagination response type
# ============================================================


T = TypeVar("T")


# ============================================================
# Generic paginated response schema
# ============================================================


class _ResultCollection:
    """Normalize Python collections without materializing JSON input."""

    @staticmethod
    def normalize_items(value: Any) -> tuple[Any, ...]:
        if not isinstance(value, (list, tuple)):
            raise ValueError("Items must be a list or tuple.")

        if len(value) > MAX_LIMIT:
            raise ValueError(f"Items must not contain more than {MAX_LIMIT} records.")

        return tuple(value)

    def __get_pydantic_core_schema__(
        self,
        source_type: Any,
        handler: GetCoreSchemaHandler,
    ) -> core_schema.CoreSchema:
        schema = handler(source_type)
        return core_schema.json_or_python_schema(
            json_schema=schema,
            python_schema=core_schema.no_info_before_validator_function(
                self.normalize_items, schema
            ),
        )


class PaginatedResponse(PaginationMeta, Generic[T]):
    """Validated generic response for paginated datasets.

    Inherit strict pagination metadata validation and add
    a typed, immutable collection of result records.

    The number of records must exactly match the expected
    item count calculated from the pagination metadata.
    """

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    # --------------------------------------------------------
    # Required result collection
    # --------------------------------------------------------

    items: Annotated[tuple[T, ...], _ResultCollection()] = Field(
        ...,
        max_length=MAX_LIMIT,
        description=(
            "Validated records belonging to the requested "
            "page. Serialized as a JSON array."
        ),
    )

    # --------------------------------------------------------
    # Collection consistency validation
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_item_count(self) -> Self:
        """Reject inconsistent result collection lengths."""

        actual_count = len(self.items)
        expected_count = self.expected_item_count

        if actual_count != expected_count:
            raise ValueError(
                "Items count is inconsistent with pagination "
                f"metadata. Expected {expected_count} records, "
                f"received {actual_count}."
            )

        return self

    # --------------------------------------------------------
    # Factory from validated metadata
    # --------------------------------------------------------

    @classmethod
    def from_meta(
        cls,
        meta: PaginationMeta,
        items: list[T] | tuple[T, ...],
    ) -> Self:
        """Construct a typed response from pagination metadata."""

        if not isinstance(meta, PaginationMeta):
            raise ValueError("Meta must be a PaginationMeta instance.")

        validated_meta = PaginationMeta.model_validate(meta.to_meta_dict())

        return cls.model_validate(
            {
                **validated_meta.to_meta_dict(),
                "items": items,
            }
        )

    # --------------------------------------------------------
    # Factory from validated pagination query
    # --------------------------------------------------------

    @classmethod
    def from_query(
        cls,
        query: PaginationQuery,
        total: int,
        items: list[T] | tuple[T, ...],
    ) -> Self:
        """Construct a typed response from a pagination query."""

        meta = PaginationMeta.from_query(
            query=query,
            total=total,
        )

        return cls.from_meta(
            meta=meta,
            items=items,
        )

    # --------------------------------------------------------
    # Calculated collection properties
    # --------------------------------------------------------

    @property
    def item_count(self) -> int:
        """Return the actual number of result records."""

        return len(self.items)

    @property
    def has_items(self) -> bool:
        """Return whether the current page contains records."""

        return bool(self.items)

    # --------------------------------------------------------
    # Response serialization
    # --------------------------------------------------------

    def to_response_dict(self) -> dict[str, Any]:
        """Return the complete JSON-compatible response."""

        return self.model_dump(mode="json")
