"""Restaurant business logic and transaction management."""

import logging
import re
import unicodedata
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.restaurant_permissions import (
    RestaurantPermission,
    has_restaurant_permission,
)
from app.db.models import Restaurant, StaffMember, StaffRole
from app.repositories.restaurant_repository import (
    RestaurantRepository,
)
from app.schemas.operating_hours import (
    OperatingHoursResponse,
    OperatingHoursUpdate,
)
from app.schemas.restaurant import (
    RestaurantCreate,
    RestaurantResponse,
    RestaurantUpdate,
)
from app.schemas.restaurant_membership import (
    RestaurantMembershipResponse,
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

logger = logging.getLogger(__name__)

P = RestaurantPermission

PROFILE_FIELDS = frozenset(
    {
        "name",
        "description",
        "email",
        "phone",
        "address_line_1",
        "address_line_2",
        "city",
        "state",
        "postal_code",
        "country",
        "currency",
        "timezone",
        "gstin",
        "logo_url",
    }
)

SETTINGS_FIELDS = frozenset(
    {
        "country",
        "currency",
        "timezone",
        "gstin",
        "tax_enabled",
        "tax_rate",
    }
)


def generate_restaurant_slug(name: str) -> str:
    """Generate a bounded, URL-compatible restaurant slug."""

    normalized = unicodedata.normalize(
        "NFKD",
        name,
    )

    ascii_name = normalized.encode("ascii", "ignore").decode("ascii").lower()

    base = re.sub(
        r"[^a-z0-9]+",
        "-",
        ascii_name,
    ).strip("-")

    base = base[:87].rstrip("-") or "restaurant"

    return f"{base}-{uuid4().hex}"


def validate_owner_name(full_name: str) -> str:
    """Validate the initial owner display name."""

    if not isinstance(full_name, str):
        raise HTTPException(
            status_code=422,
            detail="Owner name must be a string.",
        )

    normalized = full_name.strip()

    if not 1 <= len(normalized) <= 150:
        raise HTTPException(
            status_code=422,
            detail="Owner name must contain 1â€“150 characters.",
        )

    if any(ord(character) < 32 or ord(character) == 127 for character in normalized):
        raise HTTPException(
            status_code=422,
            detail="Owner name contains invalid characters.",
        )

    return normalized


def apply_allowed_fields(
    restaurant: Restaurant,
    changes: dict[str, Any],
    allowed_fields: frozenset[str],
) -> None:
    """Apply only explicitly authorized mutable fields."""

    if not changes.keys() <= allowed_fields:
        raise HTTPException(
            status_code=422,
            detail="Unsupported restaurant update fields.",
        )

    for field, value in changes.items():
        setattr(restaurant, field, value)


class RestaurantService:
    """Restaurant management for one verified user."""

    def __init__(
        self,
        db: AsyncSession,
        user_id: UUID,
    ):
        if not isinstance(user_id, UUID):
            raise HTTPException(
                status_code=401,
                detail="Invalid authenticated user.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        self.db = db
        self.user_id = user_id
        self.repository = RestaurantRepository(db)

    @asynccontextmanager
    async def transaction(
        self,
        *,
        write: bool = False,
    ) -> AsyncIterator[None]:
        """Own the transaction for a service operation."""

        try:
            yield

            if write:
                await self.db.commit()
            else:
                await self.db.rollback()

        except IntegrityError as exc:
            await self.db.rollback()

            logger.warning("Restaurant database integrity conflict.")

            raise HTTPException(
                status_code=409,
                detail="Restaurant operation conflicts with existing data.",
            ) from exc

        except SQLAlchemyError as exc:
            await self.db.rollback()

            logger.error("Restaurant database operation failed.")

            raise HTTPException(
                status_code=503,
                detail="Restaurant service unavailable.",
            ) from exc

        except BaseException:
            await self.db.rollback()
            raise

    async def _authorize(
        self,
        *,
        restaurant_id: UUID,
        permission: RestaurantPermission,
        lock: bool = False,
    ) -> StaffMember:
        """Recheck membership and permissions."""

        membership = await self.repository.get_membership(
            restaurant_id=restaurant_id,
            user_id=self.user_id,
            lock=lock,
        )

        if membership is None:
            raise HTTPException(
                status_code=404,
                detail="Restaurant not found.",
            )

        try:
            role = StaffRole(membership.role)

        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=403,
                detail="Insufficient restaurant permissions.",
            ) from exc

        if not has_restaurant_permission(
            role,
            permission,
        ):
            raise HTTPException(
                status_code=403,
                detail="Insufficient restaurant permissions.",
            )

        return membership

    async def _get_authorized_restaurant(
        self,
        *,
        restaurant_id: UUID,
        permission: RestaurantPermission,
        lock: bool = False,
    ) -> Restaurant:
        """Retrieve a restaurant after permission validation."""

        # Reads retain their original authorization order. Writes acquire the
        # tenant row before any membership row, then recheck authorization.
        if not lock:
            await self._authorize(restaurant_id=restaurant_id, permission=permission)

        restaurant = await self.repository.get_restaurant(
            restaurant_id=restaurant_id,
            user_id=self.user_id,
            lock=lock,
        )

        if restaurant is None:
            raise HTTPException(
                status_code=404,
                detail="Restaurant not found.",
            )

        if lock:
            await self._authorize(
                restaurant_id=restaurant_id, permission=permission, lock=True
            )

        return restaurant

    async def create_restaurant(
        self,
        *,
        data: RestaurantCreate,
        owner_name: str,
    ) -> RestaurantResponse:
        """Atomically create a restaurant and owner membership."""

        owner_name = validate_owner_name(owner_name)

        payload = data.model_dump(mode="python")

        restaurant = Restaurant(
            **payload,
            slug=generate_restaurant_slug(data.name),
            is_active=True,
        )

        async with self.transaction(write=True):
            restaurant = await self.repository.create_with_owner(
                restaurant=restaurant,
                user_id=self.user_id,
                full_name=owner_name,
            )

            response = RestaurantResponse.model_validate(restaurant)

        return response

    async def list_restaurants(
        self,
        query: RestaurantListQuery,
    ) -> RestaurantListResponse:
        """List restaurants within the user's active memberships."""

        async with self.transaction():
            records, total = await self.repository.list_restaurants(
                user_id=self.user_id,
                query=query,
            )

            items = [RestaurantResponse.model_validate(record) for record in records]

            response = RestaurantListResponse.from_query(
                query=query,
                total=total,
                items=items,
            )

        return response

    async def get_restaurant(
        self,
        restaurant_id: UUID,
    ) -> RestaurantResponse:
        """Retrieve an authorized restaurant."""

        async with self.transaction():
            restaurant = await self._get_authorized_restaurant(
                restaurant_id=restaurant_id,
                permission=P.VIEW_RESTAURANT,
            )

            response = RestaurantResponse.model_validate(restaurant)

        return response

    async def update_restaurant(
        self,
        restaurant_id: UUID,
        data: RestaurantUpdate,
    ) -> RestaurantResponse:
        """Update authorized restaurant profile fields."""

        async with self.transaction(write=True):
            restaurant = await self._get_authorized_restaurant(
                restaurant_id=restaurant_id,
                permission=P.UPDATE_RESTAURANT,
                lock=True,
            )

            apply_allowed_fields(
                restaurant,
                data.to_update_dict(),
                PROFILE_FIELDS,
            )

            restaurant = await self.repository.save(restaurant)

            response = RestaurantResponse.model_validate(restaurant)

        return response

    async def get_settings(
        self,
        restaurant_id: UUID,
    ) -> RestaurantSettingsResponse:
        """Retrieve restaurant configuration."""

        async with self.transaction():
            restaurant = await self._get_authorized_restaurant(
                restaurant_id=restaurant_id,
                permission=P.VIEW_SETTINGS,
            )

            response = RestaurantSettingsResponse.model_validate(restaurant)

        return response

    async def update_settings(
        self,
        restaurant_id: UUID,
        data: RestaurantSettingsUpdate,
    ) -> RestaurantSettingsResponse:
        """Update authorized restaurant settings."""

        async with self.transaction(write=True):
            restaurant = await self._get_authorized_restaurant(
                restaurant_id=restaurant_id,
                permission=P.UPDATE_SETTINGS,
                lock=True,
            )

            apply_allowed_fields(
                restaurant,
                data.to_update_dict(),
                SETTINGS_FIELDS,
            )

            restaurant = await self.repository.save(restaurant)

            response = RestaurantSettingsResponse.model_validate(restaurant)

        return response

    async def update_status(
        self,
        restaurant_id: UUID,
        data: RestaurantStatusUpdate,
    ) -> RestaurantResponse:
        """Activate or deactivate an owned restaurant."""

        async with self.transaction(write=True):
            restaurant = await self._get_authorized_restaurant(
                restaurant_id=restaurant_id,
                permission=P.UPDATE_STATUS,
                lock=True,
            )

            restaurant.is_active = data.is_active

            restaurant = await self.repository.save(restaurant)

            response = RestaurantResponse.model_validate(restaurant)

        return response

    async def get_operating_hours(
        self,
        restaurant_id: UUID,
    ) -> OperatingHoursResponse:
        """Retrieve the restaurant's operating schedule."""

        async with self.transaction():
            restaurant = await self._get_authorized_restaurant(
                restaurant_id=restaurant_id,
                permission=P.VIEW_OPERATING_HOURS,
            )

            response = OperatingHoursResponse.model_validate(restaurant)

        return response

    async def update_operating_hours(
        self,
        restaurant_id: UUID,
        data: OperatingHoursUpdate,
    ) -> OperatingHoursResponse:
        """Replace, patch or clear the operating schedule."""

        async with self.transaction(write=True):
            restaurant = await self._get_authorized_restaurant(
                restaurant_id=restaurant_id,
                permission=P.UPDATE_OPERATING_HOURS,
                lock=True,
            )

            try:
                changes = data.to_update_dict(restaurant.operating_hours)

            except (ValidationError, ValueError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail="Invalid operating hours update.",
                ) from exc

            apply_allowed_fields(
                restaurant,
                changes,
                frozenset({"operating_hours"}),
            )

            restaurant = await self.repository.save(restaurant)

            response = OperatingHoursResponse.model_validate(restaurant)

        return response

    async def get_membership(
        self,
        restaurant_id: UUID,
    ) -> RestaurantMembershipResponse:
        """Retrieve the current user's membership."""

        async with self.transaction():
            membership = await self._authorize(
                restaurant_id=restaurant_id,
                permission=P.VIEW_MEMBERSHIP,
            )

            response = RestaurantMembershipResponse.model_validate(membership)

        return response

    async def get_summary(
        self,
    ) -> RestaurantSummaryResponse:
        """Retrieve tenant-scoped dashboard counts."""

        async with self.transaction():
            active, inactive = await self.repository.get_summary(user_id=self.user_id)

            response = RestaurantSummaryResponse.from_counts(
                active=active,
                inactive=inactive,
            )

        return response
