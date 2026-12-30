"""Staff directory query and response."""

from typing import Literal

from app.schemas.pagination import PaginatedResponse, PaginationQuery
from app.schemas.restaurant_membership import RestaurantMembershipResponse
from app.schemas.restaurant_query import SearchQuery


class StaffListQuery(PaginationQuery, SearchQuery):
    role: Literal[
        "all", "owner", "admin", "manager", "waiter", "kitchen", "cashier", "staff"
    ] = "all"
    status: Literal["all", "active", "inactive"] = "all"


class StaffListResponse(PaginatedResponse[RestaurantMembershipResponse]):
    pass
