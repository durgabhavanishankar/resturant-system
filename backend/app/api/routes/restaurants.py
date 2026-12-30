"""Production restaurant management REST API."""

from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    status,
)
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.restaurant_access import (
    get_authenticated_user_id,
)
from app.db.session import get_db
from app.schemas.api_response import APIResponse
from app.schemas.operating_hours import (
    OperatingHoursResponse,
    OperatingHoursUpdate,
)
from app.schemas.restaurant import (
    RestaurantResponse,
    RestaurantUpdate,
)
from app.schemas.restaurant_membership import (
    RestaurantMembershipResponse,
)
from app.schemas.restaurant_onboarding import (
    RestaurantOnboardingRequest,
)
from app.schemas.restaurant_query import (
    RestaurantListQuery,
    RestaurantListResponse,
)
from app.schemas.restaurant_settings import (
    RestaurantSettingsResponse,
    RestaurantSettingsUpdate,
    RestaurantStatusUpdate,
)
from app.schemas.restaurant_summary import (
    RestaurantSummaryResponse,
)
from app.services.restaurant_service import RestaurantService

router = APIRouter(
    prefix="/api/v1/restaurants",
    tags=["Restaurants"],
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Insufficient permissions"},
        404: {"description": "Restaurant not found"},
        409: {"description": "Database integrity conflict"},
        422: {"description": "Invalid request"},
        503: {"description": "Service unavailable"},
    },
)

# ============================================================
# Dependencies
# ============================================================


async def get_restaurant_service(
    user_id: Annotated[
        UUID,
        Depends(get_authenticated_user_id),
    ],
    db: Annotated[
        AsyncSession,
        Depends(get_db),
    ],
) -> RestaurantService:
    """Create a request-scoped restaurant service."""

    return RestaurantService(
        db=db,
        user_id=user_id,
    )


RestaurantServiceDependency = Annotated[
    RestaurantService,
    Depends(get_restaurant_service),
]


def get_restaurant_list_query(
    request: Request,
    page: Annotated[
        str,
        Query(description="Page number from 1 to 10000."),
    ] = "1",
    limit: Annotated[
        str,
        Query(description="Page size from 1 to 100."),
    ] = "20",
    search: Annotated[
        str | None,
        Query(
            max_length=1000,
            description="Optional restaurant search keyword.",
        ),
    ] = None,
    status_filter: Annotated[
        str,
        Query(
            alias="status",
            description="active, inactive or all.",
        ),
    ] = "active",
) -> RestaurantListQuery:
    """Validate raw query parameters using existing schemas."""

    allowed_parameters = {
        "page",
        "limit",
        "search",
        "status",
    }

    for key in request.query_params.keys():
        if key not in allowed_parameters:
            raise HTTPException(
                status_code=422,
                detail="Unsupported restaurant query parameter.",
            )

        if len(request.query_params.getlist(key)) != 1:
            raise HTTPException(
                status_code=422,
                detail="Duplicate restaurant query parameter.",
            )

    try:
        return RestaurantListQuery(
            page=page,
            limit=limit,
            search=search,
            status=status_filter,
        )

    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid restaurant query parameters.",
        ) from exc


RestaurantListQueryDependency = Annotated[
    RestaurantListQuery,
    Depends(get_restaurant_list_query),
]

# ============================================================
# Restaurant collection endpoints
# ============================================================


@router.post(
    "",
    response_model=APIResponse[RestaurantResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Create a restaurant",
)
async def create_restaurant(
    data: RestaurantOnboardingRequest,
    service: RestaurantServiceDependency,
) -> APIResponse[RestaurantResponse]:
    """Create a restaurant and authenticated owner membership."""

    result = await service.create_restaurant(
        data=data.to_restaurant_create(),
        owner_name=data.owner_name,
    )

    return APIResponse[RestaurantResponse](
        message="Restaurant created successfully.",
        data=result,
    )


@router.get(
    "",
    response_model=APIResponse[RestaurantListResponse],
    summary="List accessible restaurants",
)
async def list_restaurants(
    service: RestaurantServiceDependency,
    query: RestaurantListQueryDependency,
) -> APIResponse[RestaurantListResponse]:
    """List restaurants accessible to the authenticated user."""

    result = await service.list_restaurants(query)

    return APIResponse[RestaurantListResponse](
        message="Restaurants retrieved successfully.",
        data=result,
    )


# Static route must precede the dynamic UUID route.


@router.get(
    "/summary",
    response_model=APIResponse[RestaurantSummaryResponse],
    summary="Get restaurant dashboard summary",
)
async def get_restaurant_summary(
    service: RestaurantServiceDependency,
) -> APIResponse[RestaurantSummaryResponse]:
    """Return tenant-scoped restaurant dashboard counts."""

    result = await service.get_summary()

    return APIResponse[RestaurantSummaryResponse](
        message="Restaurant summary retrieved successfully.",
        data=result,
    )


# ============================================================
# Individual restaurant endpoints
# ============================================================


@router.get(
    "/{restaurant_id}",
    response_model=APIResponse[RestaurantResponse],
    summary="Get restaurant details",
)
async def get_restaurant(
    restaurant_id: UUID,
    service: RestaurantServiceDependency,
) -> APIResponse[RestaurantResponse]:
    """Retrieve an authorized restaurant."""

    result = await service.get_restaurant(restaurant_id)

    return APIResponse[RestaurantResponse](
        message="Restaurant retrieved successfully.",
        data=result,
    )


@router.patch(
    "/{restaurant_id}",
    response_model=APIResponse[RestaurantResponse],
    summary="Update restaurant profile",
)
async def update_restaurant(
    restaurant_id: UUID,
    data: RestaurantUpdate,
    service: RestaurantServiceDependency,
) -> APIResponse[RestaurantResponse]:
    """Update authorized restaurant profile fields."""

    result = await service.update_restaurant(
        restaurant_id,
        data,
    )

    return APIResponse[RestaurantResponse](
        message="Restaurant updated successfully.",
        data=result,
    )


# ============================================================
# Restaurant settings
# ============================================================


@router.get(
    "/{restaurant_id}/settings",
    response_model=APIResponse[RestaurantSettingsResponse],
    summary="Get restaurant settings",
)
async def get_restaurant_settings(
    restaurant_id: UUID,
    service: RestaurantServiceDependency,
) -> APIResponse[RestaurantSettingsResponse]:
    """Retrieve authorized restaurant settings."""

    result = await service.get_settings(restaurant_id)

    return APIResponse[RestaurantSettingsResponse](
        message="Restaurant settings retrieved successfully.",
        data=result,
    )


@router.patch(
    "/{restaurant_id}/settings",
    response_model=APIResponse[RestaurantSettingsResponse],
    summary="Update restaurant settings",
)
async def update_restaurant_settings(
    restaurant_id: UUID,
    data: RestaurantSettingsUpdate,
    service: RestaurantServiceDependency,
) -> APIResponse[RestaurantSettingsResponse]:
    """Update authorized restaurant configuration."""

    result = await service.update_settings(
        restaurant_id,
        data,
    )

    return APIResponse[RestaurantSettingsResponse](
        message="Restaurant settings updated successfully.",
        data=result,
    )


# ============================================================
# Restaurant status
# ============================================================


@router.patch(
    "/{restaurant_id}/status",
    response_model=APIResponse[RestaurantResponse],
    summary="Update restaurant status",
)
async def update_restaurant_status(
    restaurant_id: UUID,
    data: RestaurantStatusUpdate,
    service: RestaurantServiceDependency,
) -> APIResponse[RestaurantResponse]:
    """Activate or deactivate a restaurant as its owner."""

    result = await service.update_status(
        restaurant_id,
        data,
    )

    return APIResponse[RestaurantResponse](
        message="Restaurant status updated successfully.",
        data=result,
    )


# ============================================================
# Restaurant operating hours
# ============================================================


@router.get(
    "/{restaurant_id}/operating-hours",
    response_model=APIResponse[OperatingHoursResponse],
    summary="Get restaurant operating hours",
)
async def get_restaurant_operating_hours(
    restaurant_id: UUID,
    service: RestaurantServiceDependency,
) -> APIResponse[OperatingHoursResponse]:
    """Retrieve the authorized operating schedule."""

    result = await service.get_operating_hours(restaurant_id)

    return APIResponse[OperatingHoursResponse](
        message="Operating hours retrieved successfully.",
        data=result,
    )


@router.patch(
    "/{restaurant_id}/operating-hours",
    response_model=APIResponse[OperatingHoursResponse],
    summary="Update restaurant operating hours",
)
async def update_restaurant_operating_hours(
    restaurant_id: UUID,
    data: OperatingHoursUpdate,
    service: RestaurantServiceDependency,
) -> APIResponse[OperatingHoursResponse]:
    """Replace, patch or clear the operating schedule."""

    result = await service.update_operating_hours(
        restaurant_id,
        data,
    )

    return APIResponse[OperatingHoursResponse](
        message="Operating hours updated successfully.",
        data=result,
    )


# ============================================================
# Current user membership
# ============================================================


@router.get(
    "/{restaurant_id}/membership",
    response_model=APIResponse[RestaurantMembershipResponse],
    summary="Get current user's restaurant membership",
)
async def get_restaurant_membership(
    restaurant_id: UUID,
    service: RestaurantServiceDependency,
) -> APIResponse[RestaurantMembershipResponse]:
    """Retrieve the authenticated user's membership."""

    result = await service.get_membership(restaurant_id)

    return APIResponse[RestaurantMembershipResponse](
        message="Restaurant membership retrieved successfully.",
        data=result,
    )
