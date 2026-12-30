"""Restaurant-scoped authorization dependencies."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.restaurant_permissions import (
    RestaurantPermission,
    has_restaurant_permission,
)
from app.core.security import get_current_user
from app.db.models import Restaurant, StaffMember, StaffRole
from app.db.session import get_db

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RestaurantAccessContext:
    """Validated restaurant authorization context."""

    restaurant_id: UUID
    user_id: UUID
    membership_id: UUID
    role: StaffRole
    restaurant_is_active: bool

    def allows(
        self,
        permission: RestaurantPermission,
    ) -> bool:
        """Check a restaurant management permission."""

        return has_restaurant_permission(
            self.role,
            permission,
        )

    def require(
        self,
        permission: RestaurantPermission,
    ) -> None:
        """Reject an operation without the required permission."""

        if not self.allows(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient restaurant permissions.",
            )


def extract_authenticated_user_id(
    current_user: Mapping[str, Any],
) -> UUID:
    """Extract the verified user's UUID."""

    if not isinstance(current_user, Mapping):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    value = current_user.get("id")

    if isinstance(value, UUID):
        return value

    if not isinstance(value, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return UUID(value)

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def accessible_restaurant_ids(
    user_id: UUID,
) -> Select:
    """Select restaurant IDs belonging to active memberships."""

    if not isinstance(user_id, UUID):
        raise ValueError("Authenticated user ID must be a UUID.")

    return select(StaffMember.restaurant_id).where(
        StaffMember.user_id == user_id,
        StaffMember.is_active.is_(True),
    )


async def get_authenticated_user_id(
    current_user: Annotated[
        dict[str, Any],
        Depends(get_current_user),
    ],
) -> UUID:
    """Resolve the verified authentication identity."""

    return extract_authenticated_user_id(current_user)


async def resolve_restaurant_access(
    *,
    db: AsyncSession,
    restaurant_id: UUID,
    user_id: UUID,
) -> RestaurantAccessContext:
    """Resolve active membership for a specific restaurant."""

    if not isinstance(user_id, UUID):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authenticated user.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not isinstance(restaurant_id, UUID):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant not found.",
        )

    statement = (
        select(
            StaffMember.id.label("membership_id"),
            StaffMember.restaurant_id,
            StaffMember.user_id,
            StaffMember.role,
            Restaurant.is_active.label("restaurant_is_active"),
        )
        .join(
            Restaurant,
            Restaurant.id == StaffMember.restaurant_id,
        )
        .where(
            StaffMember.restaurant_id == restaurant_id,
            StaffMember.user_id == user_id,
            StaffMember.is_active.is_(True),
        )
    )

    try:
        result = await db.execute(statement)
        membership = result.mappings().one_or_none()

    except SQLAlchemyError as exc:
        logger.error("Restaurant authorization database lookup failed.")

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Restaurant authorization unavailable.",
        ) from exc

    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Restaurant not found.",
        )

    try:
        role = StaffRole(membership["role"])

    except (TypeError, ValueError) as exc:
        logger.error("Unsupported role encountered during authorization.")

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient restaurant permissions.",
        ) from exc

    return RestaurantAccessContext(
        restaurant_id=membership["restaurant_id"],
        user_id=membership["user_id"],
        membership_id=membership["membership_id"],
        role=role,
        restaurant_is_active=membership["restaurant_is_active"],
    )


async def get_restaurant_access(
    restaurant_id: UUID,
    user_id: Annotated[
        UUID,
        Depends(get_authenticated_user_id),
    ],
    db: Annotated[
        AsyncSession,
        Depends(get_db),
    ],
) -> RestaurantAccessContext:
    """FastAPI dependency for active restaurant membership."""

    return await resolve_restaurant_access(
        db=db,
        restaurant_id=restaurant_id,
        user_id=user_id,
    )


def require_restaurant_permission(
    permission: RestaurantPermission,
) -> Callable[..., Awaitable[RestaurantAccessContext]]:
    """Create a permission-enforcing FastAPI dependency."""

    if not isinstance(
        permission,
        RestaurantPermission,
    ):
        raise ValueError("Unsupported restaurant permission.")

    async def dependency(
        access: Annotated[
            RestaurantAccessContext,
            Depends(get_restaurant_access),
        ],
    ) -> RestaurantAccessContext:
        access.require(permission)

        return access

    return dependency
