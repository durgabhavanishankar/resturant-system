from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.kitchen_permissions import allowed
from app.db.models import (
    KitchenSettings,
    KitchenStation,
    KitchenStationAssignment,
    KitchenTicket,
    MenuCategory,
    MenuItem,
    StaffRole,
)
from app.repositories.staff_repository import StaffRepository
from app.services.menu_service import payload


class KitchenService:
    def __init__(self, db, uid):
        self.db = db
        self.uid = uid
        self.repo = StaffRepository(db)

    @asynccontextmanager
    async def transaction(self, rid, write=False):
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
            except (ValueError, TypeError):
                raise HTTPException(403, "Kitchen permission denied") from None
            if not allowed(role, write):
                raise HTTPException(403, "Kitchen permission denied")
            if not restaurant.is_active:
                raise HTTPException(409, "Restaurant inactive")
            yield
            if write:
                await self.db.commit()
            else:
                await self.db.rollback()
        except IntegrityError:
            await self.db.rollback()
            raise HTTPException(409, "Kitchen configuration conflict") from None
        except SQLAlchemyError:
            await self.db.rollback()
            raise HTTPException(503, "Kitchen service unavailable") from None
        except BaseException:
            await self.db.rollback()
            raise

    async def target(self, model, rid, oid, active=False):
        row = await self.db.scalar(
            select(model).where(model.restaurant_id == rid, model.id == oid)
        )
        if row is None:
            raise HTTPException(404, "Kitchen resource not found")
        if active and not row.is_active:
            raise HTTPException(409, "Resource inactive")
        return row

    async def save(self, row):
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        return payload(row)

    async def listing(self, model, rid, page, limit):
        q = select(model).where(model.restaurant_id == rid)
        total = await self.db.scalar(select(func.count()).select_from(q.subquery()))
        rows = (
            await self.db.scalars(
                q.order_by(model.id).offset((page - 1) * limit).limit(limit)
            )
        ).all()
        return dict(
            items=[payload(row) for row in rows], total=total, page=page, limit=limit
        )

    async def deactivate(self, rid, oid):
        row = await self.target(KitchenStation, rid, oid)
        for model, condition in (
            (KitchenStationAssignment, KitchenStationAssignment.station_id == oid),
            (KitchenSettings, KitchenSettings.default_station_id == oid),
            (
                KitchenTicket,
                (KitchenTicket.station_id == oid)
                & KitchenTicket.status.in_(["pending", "preparing"]),
            ),
        ):
            if await self.db.scalar(
                select(func.count())
                .select_from(model)
                .where(model.restaurant_id == rid, condition)
            ):
                raise HTTPException(
                    409, "Station has routing, settings or unfinished tickets"
                )
        row.is_active = False
        row.updated_at = datetime.now(timezone.utc)
        return await self.save(row)

    async def assignment(self, rid, body):
        await self.target(KitchenStation, rid, body.station_id, True)
        if body.menu_item_id is not None:
            await self.target(MenuItem, rid, body.menu_item_id, True)
        else:
            await self.target(MenuCategory, rid, body.category_id, True)
        return await self.save(
            KitchenStationAssignment(restaurant_id=rid, **body.model_dump())
        )

    async def settings(self, rid, body=None):
        row = await self.db.get(KitchenSettings, rid)
        if body is None:
            return (
                payload(row)
                if row is not None
                else dict(
                    restaurant_id=rid,
                    default_station_id=None,
                    target_minutes=20,
                    updated_at=None,
                )
            )
        if body.default_station_id is not None:
            await self.target(KitchenStation, rid, body.default_station_id, True)
        if row is None:
            row = KitchenSettings(restaurant_id=rid)
        for key, value in body.model_dump(exclude_unset=True).items():
            setattr(row, key, value)
        row.updated_at = datetime.now(timezone.utc)
        return await self.save(row)
