"""Tenant-scoped menu operations using restaurant-first write locks."""

from contextlib import asynccontextmanager
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.menu_permissions import has_menu_permission
from app.db.models import (
    MenuAddonGroup,
    MenuAddonOption,
    MenuCategory,
    MenuItem,
    MenuItemVariant,
    StaffRole,
)
from app.repositories.staff_repository import StaffRepository


def payload(row):
    return {
        c.name: str(v) if isinstance(v := getattr(row, c.name), Decimal) else v
        for c in row.__table__.columns
    }


class MenuService:
    def __init__(self, db, uid):
        self.db, self.uid = db, uid
        self.repo = StaffRepository(db)

    @asynccontextmanager
    async def transaction(self, rid, permission, write=False):
        try:
            actor = await self.repo.membership(rid, self.uid)
            if actor is None or not actor.is_active:
                raise HTTPException(404, "Restaurant not found")
            restaurant = await self.repo.restaurant(rid, lock=write)
            actor = await self.repo.membership(rid, self.uid, lock=write)
            if restaurant is None or actor is None or not actor.is_active:
                raise HTTPException(404, "Restaurant not found")
            try:
                role = StaffRole(actor.role)
            except ValueError:
                raise HTTPException(403, "Insufficient menu permissions") from None
            if not has_menu_permission(role, permission):
                raise HTTPException(403, "Insufficient menu permissions")
            if write and not restaurant.is_active:
                raise HTTPException(409, "Restaurant is inactive")
            yield
            if write:
                await self.db.commit()
            else:
                await self.db.rollback()
        except IntegrityError:
            await self.db.rollback()
            raise HTTPException(409, "Menu data conflict") from None
        except SQLAlchemyError:
            await self.db.rollback()
            raise HTTPException(503, "Menu service unavailable") from None
        except BaseException:
            await self.db.rollback()
            raise

    async def target(self, model, rid, oid):
        row = (
            await self.db.execute(
                select(model).where(model.restaurant_id == rid, model.id == oid)
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(404, "Menu resource not found")
        return row

    async def parent(self, model, rid, oid):
        row = await self.target(model, rid, oid)
        if not row.is_active:
            raise HTTPException(409, "Parent is inactive")
        return row

    async def listing(self, model, rid, page, limit, active, **filters):
        conditions = [model.restaurant_id == rid]
        if active is not None:
            conditions.append(model.is_active == active)
        conditions.extend(
            getattr(model, k) == v for k, v in filters.items() if v is not None
        )
        total = await self.db.scalar(
            select(func.count()).select_from(model).where(*conditions)
        )
        rows = (
            await self.db.scalars(
                select(model)
                .where(*conditions)
                .order_by(model.sort_order, model.id)
                .offset((page - 1) * limit)
                .limit(limit)
            )
        ).all()
        return {
            "items": [payload(r) for r in rows],
            "total": total,
            "page": page,
            "limit": limit,
        }

    async def save(self, row):
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        return payload(row)

    async def quote(self, rid, item_id, body):
        item = await self.target(MenuItem, rid, item_id)
        await self.parent(MenuCategory, rid, item.category_id)
        if not item.is_active or not item.is_available:
            raise HTTPException(409, "Item unavailable")
        base = item.price
        if body.variant_id is not None:
            variant = await self.target(MenuItemVariant, rid, body.variant_id)
            if (
                variant.menu_item_id != item_id
                or not variant.is_active
                or not variant.is_available
            ):
                raise HTTPException(422, "Invalid variant")
            base = variant.price
        groups = (
            await self.db.scalars(
                select(MenuAddonGroup).where(
                    MenuAddonGroup.restaurant_id == rid,
                    MenuAddonGroup.menu_item_id == item_id,
                    MenuAddonGroup.is_active.is_(True),
                )
            )
        ).all()
        counts = {g.id: 0 for g in groups}
        extras = Decimal("0.00")
        for oid in body.option_ids:
            option = await self.target(MenuAddonOption, rid, oid)
            if (
                option.group_id not in counts
                or not option.is_active
                or not option.is_available
            ):
                raise HTTPException(422, "Invalid add-on option")
            counts[option.group_id] += 1
            extras += option.price
        if any(
            not g.min_selections <= counts[g.id] <= g.max_selections for g in groups
        ):
            raise HTTPException(422, "Invalid add-on selection count")
        return {
            "base_price": str(base),
            "addons_price": str(extras),
            "unit_price": str(base + extras),
            "quantity": body.quantity,
            "subtotal": str((base + extras) * body.quantity),
        }
