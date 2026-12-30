"""Tenant-scoped restaurant database operations."""

from uuid import UUID

from sqlalchemy import func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.dependencies.restaurant_access import (
    accessible_restaurant_ids,
)
from app.db.models import Restaurant, StaffMember, StaffRole
from app.schemas.restaurant_query import (
    RestaurantListQuery,
    RestaurantStatusFilter,
)


def escape_search(value: str) -> str:
    """Escape SQL LIKE wildcard characters."""

    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class RestaurantRepository:
    """Restaurant persistence without independent commits."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_with_owner(
        self,
        *,
        restaurant: Restaurant,
        user_id: UUID,
        full_name: str,
    ) -> Restaurant:
        """Insert a restaurant and its initial owner."""

        self.db.add(restaurant)

        await self.db.flush()

        membership = StaffMember(
            restaurant_id=restaurant.id,
            user_id=user_id,
            role=StaffRole.owner.value,
            full_name=full_name,
            is_active=True,
        )

        self.db.add(membership)

        await self.db.flush()
        await self.db.refresh(restaurant)

        return restaurant

    async def get_membership(
        self,
        *,
        restaurant_id: UUID,
        user_id: UUID,
        lock: bool = False,
    ) -> StaffMember | None:
        """Retrieve an active membership for the current user."""

        statement = select(StaffMember).where(
            StaffMember.restaurant_id == restaurant_id,
            StaffMember.user_id == user_id,
            StaffMember.is_active.is_(True),
        )

        if lock:
            statement = statement.with_for_update()

        statement = statement.execution_options(populate_existing=True)

        result = await self.db.execute(statement)

        return result.scalar_one_or_none()

    async def get_restaurant(
        self,
        *,
        restaurant_id: UUID,
        user_id: UUID,
        lock: bool = False,
    ) -> Restaurant | None:
        """Retrieve a restaurant within the user's scope."""

        statement = select(Restaurant).where(
            Restaurant.id == restaurant_id,
            Restaurant.id.in_(accessible_restaurant_ids(user_id)),
        )

        if lock:
            statement = statement.with_for_update(of=Restaurant)

        statement = statement.execution_options(populate_existing=True)

        result = await self.db.execute(statement)

        return result.scalar_one_or_none()

    async def list_restaurants(
        self,
        *,
        user_id: UUID,
        query: RestaurantListQuery,
    ) -> tuple[list[Restaurant], int]:
        """Retrieve page records and count in one statement."""

        conditions = [Restaurant.id.in_(accessible_restaurant_ids(user_id))]

        if query.status is RestaurantStatusFilter.ACTIVE:
            conditions.append(Restaurant.is_active.is_(True))

        elif query.status is RestaurantStatusFilter.INACTIVE:
            conditions.append(Restaurant.is_active.is_(False))

        if query.search is not None:
            pattern = f"%{escape_search(query.search)}%"

            conditions.append(
                or_(
                    Restaurant.name.ilike(pattern, escape="\\"),
                    Restaurant.slug.ilike(pattern, escape="\\"),
                    Restaurant.city.ilike(pattern, escape="\\"),
                    Restaurant.state.ilike(pattern, escape="\\"),
                )
            )

        filtered = select(Restaurant).where(*conditions).cte("filtered_restaurants")

        totals = select(func.count().label("total")).select_from(filtered).subquery()

        page = (
            select(filtered)
            .order_by(
                filtered.c.name.asc(),
                filtered.c.id.asc(),
            )
            .offset(query.offset)
            .limit(query.limit)
            .subquery()
        )

        page_restaurant = aliased(
            Restaurant,
            page,
        )

        statement = (
            select(
                totals.c.total,
                page_restaurant,
            )
            .select_from(totals)
            .outerjoin(page, true())
            .order_by(
                page.c.name.asc(),
                page.c.id.asc(),
            )
            .execution_options(populate_existing=True)
        )

        result = await self.db.execute(statement)

        rows = result.all()

        total = int(rows[0][0])

        restaurants = [restaurant for _, restaurant in rows if restaurant is not None]

        return restaurants, total

    async def get_summary(
        self,
        *,
        user_id: UUID,
    ) -> tuple[int, int]:
        """Count accessible active and inactive restaurants."""

        statement = select(
            func.count().filter(Restaurant.is_active.is_(True)).label("active"),
            func.count().filter(Restaurant.is_active.is_(False)).label("inactive"),
        ).where(Restaurant.id.in_(accessible_restaurant_ids(user_id)))

        result = await self.db.execute(statement)

        active, inactive = result.one()

        return int(active), int(inactive)

    async def save(
        self,
        restaurant: Restaurant,
    ) -> Restaurant:
        """Flush and refresh an authorized restaurant record."""

        await self.db.flush()
        await self.db.refresh(restaurant)

        return restaurant
