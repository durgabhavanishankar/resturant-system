"""Restaurant listing query and response schemas."""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.pagination import PaginatedResponse, PaginationQuery
from app.schemas.restaurant import RestaurantResponse

# ============================================================
# Search configuration
# ============================================================

MIN_SEARCH_LENGTH = 1
MAX_SEARCH_LENGTH = 100
MAX_RAW_SEARCH_LENGTH = 1_000


# ============================================================
# Search normalization
# ============================================================


def normalize_search_query(value: Any) -> str | None:
    """Validate and normalize an optional search query.

    Preserve Unicode text, original case, internal whitespace
    and legitimate punctuation.

    Empty normalized strings disable search.
    """

    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError("Search must be a string or null.")

    if len(value) > MAX_RAW_SEARCH_LENGTH:
        raise ValueError(
            f"Raw search must not exceed {MAX_RAW_SEARCH_LENGTH} characters."
        )

    if "\x00" in value:
        raise ValueError("Search must not contain null characters.")

    normalized = value.strip()

    if not normalized:
        return None

    if any(ord(character) < 32 or ord(character) == 127 for character in normalized):
        raise ValueError("Search must not contain ASCII control characters.")

    if len(normalized) > MAX_SEARCH_LENGTH:
        raise ValueError(f"Search must not exceed {MAX_SEARCH_LENGTH} characters.")

    return normalized


# ============================================================
# Search query schema
# ============================================================


class SearchQuery(BaseModel):
    """Validated optional search parameters."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    search: str | None = Field(
        default=None,
        strict=True,
        min_length=MIN_SEARCH_LENGTH,
        max_length=MAX_SEARCH_LENGTH,
        description=(
            "Optional search keyword. Surrounding whitespace "
            "is removed. Empty values disable search. "
            "Maximum normalized length is 100 characters."
        ),
        examples=[
            "Paradise",
            "Biryani House",
            "Visakhapatnam",
            "Café",
        ],
    )

    # --------------------------------------------------------
    # Field validation
    # --------------------------------------------------------

    @field_validator("search", mode="before")
    @classmethod
    def validate_search(
        cls,
        value: Any,
    ) -> str | None:
        """Validate and normalize the search keyword."""

        return normalize_search_query(value)

    # --------------------------------------------------------
    # Search state
    # --------------------------------------------------------

    @property
    def has_search(self) -> bool:
        """Return whether a search keyword is configured."""

        return self.search is not None

    # --------------------------------------------------------
    # Serialization
    # --------------------------------------------------------

    def to_query_dict(self) -> dict[str, str | None]:
        """Return normalized search query parameters."""

        return {
            "search": self.search,
        }


# ============================================================
# Restaurant status enumeration
# ============================================================


class RestaurantStatusFilter(StrEnum):
    """Supported administrative restaurant status filters."""

    ACTIVE = "active"
    INACTIVE = "inactive"
    ALL = "all"


DEFAULT_RESTAURANT_STATUS = RestaurantStatusFilter.ACTIVE

RESTAURANT_STATUS_VALUES = tuple(status.value for status in RestaurantStatusFilter)


# ============================================================
# Restaurant status normalization
# ============================================================


def normalize_restaurant_status(
    value: Any,
) -> RestaurantStatusFilter:
    """Validate an exact restaurant status filter."""

    if isinstance(value, RestaurantStatusFilter):
        return value

    if type(value) is not str:
        raise ValueError("Restaurant status must be a valid status string.")

    try:
        return RestaurantStatusFilter(value)

    except ValueError as exc:
        allowed = ", ".join(RESTAURANT_STATUS_VALUES)

        raise ValueError(f"Restaurant status must be one of: {allowed}.") from exc


# ============================================================
# Restaurant status query schema
# ============================================================


class RestaurantStatusQuery(BaseModel):
    """Validated restaurant administrative status parameters."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    status: RestaurantStatusFilter = Field(
        default=DEFAULT_RESTAURANT_STATUS,
        description=(
            "Filter restaurants by administrative status. "
            "Active returns active restaurants, inactive returns "
            "inactive restaurants, and all includes both."
        ),
        examples=[
            "active",
            "inactive",
            "all",
        ],
    )

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(
        cls,
        value: Any,
    ) -> RestaurantStatusFilter:
        """Validate and normalize the status filter."""

        return normalize_restaurant_status(value)

    @property
    def is_active_filter(self) -> bool | None:
        """Return the repository-compatible activation filter."""

        if self.status is RestaurantStatusFilter.ACTIVE:
            return True

        if self.status is RestaurantStatusFilter.INACTIVE:
            return False

        return None

    @property
    def has_status_filter(self) -> bool:
        """Return whether administrative filtering is enabled."""

        return self.status is not RestaurantStatusFilter.ALL

    def to_query_dict(self) -> dict[str, str]:
        """Return normalized restaurant status parameters."""

        return {
            "status": self.status.value,
        }


# ============================================================
# Combined restaurant listing query schema
# ============================================================


class RestaurantListQuery(
    PaginationQuery,
    SearchQuery,
    RestaurantStatusQuery,
):
    """Validated restaurant listing query parameters.

    Combine pagination, optional keyword search and
    administrative restaurant status filtering.

    Tenant identity and membership authorization must be
    determined by the authenticated backend context.
    """

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        frozen=True,
        validate_default=True,
        revalidate_instances="always",
    )

    def to_query_dict(
        self,
    ) -> dict[str, int | str | None]:
        """Return all normalized listing query parameters."""

        return {
            "page": self.page,
            "limit": self.limit,
            "search": self.search,
            "status": self.status.value,
        }


# ============================================================
# Restaurant listing response schema
# ============================================================


class RestaurantListResponse(PaginatedResponse[RestaurantResponse]):
    """Validated paginated restaurant listing response.

    Combine consistent pagination metadata with strictly
    validated restaurant response records.

    Result records are stored internally as an immutable
    tuple and serialized as a JSON array.

    The total and result records must originate from the
    same authorized and filtered dataset.
    """
