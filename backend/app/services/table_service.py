"""Table transactions use the established restaurant-first write lock order."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import String, cast, func, or_, select, true
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import aliased

from app.core.table_permissions import TablePermission, has_table_permission
from app.core.table_qr import generate_table_qr_token, valid_table_qr_token
from app.db.models import RestaurantTable, StaffRole, TableSession
from app.repositories.restaurant_repository import escape_search
from app.repositories.staff_repository import StaffRepository
from app.schemas.tables import TableResponse


def table_payload(row):
    return TableResponse.model_validate(row).model_dump(mode="json")


class TableService:
    def __init__(self, db, uid):
        self.db, self.uid = db, uid
        self.repo = StaffRepository(db)

    @asynccontextmanager
    async def transaction(self, write=False):
        try:
            yield
            if write:
                await self.db.commit()
            else:
                await self.db.rollback()
        except IntegrityError:
            await self.db.rollback()
            raise HTTPException(
                409, "Table operation conflicts with existing data"
            ) from None
        except SQLAlchemyError:
            await self.db.rollback()
            raise HTTPException(503, "Table service unavailable") from None
        except BaseException:
            await self.db.rollback()
            raise

    async def authorize(self, rid, permission, write=False):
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
            raise HTTPException(403, "Insufficient table permissions") from None
        if not has_table_permission(role, permission):
            raise HTTPException(403, "Insufficient table permissions")
        if write and not restaurant.is_active:
            raise HTTPException(409, "Restaurant is inactive")

    async def target(self, rid, tid):
        row = (
            await self.db.execute(
                select(RestaurantTable)
                .where(RestaurantTable.restaurant_id == rid, RestaurantTable.id == tid)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(404, "Table not found")
        return row

    async def create(self, rid, bodies):
        async with self.transaction(write=True):
            await self.authorize(rid, TablePermission.EDIT, write=True)
            rows = [
                RestaurantTable(
                    restaurant_id=rid,
                    qr_token=generate_table_qr_token(),
                    **body.model_dump(),
                )
                for body in bodies
            ]
            self.db.add_all(rows)
            await self.db.flush()
            for row in rows:
                await self.db.refresh(row)
            return [table_payload(row) for row in rows]

    async def listing(self, rid, page, limit, status, search):
        async with self.transaction():
            await self.authorize(rid, TablePermission.VIEW)
            model = RestaurantTable
            conditions = [model.restaurant_id == rid]
            if status != "all":
                conditions.append(model.is_active.is_(status == "active"))
            if search.strip():
                pattern = "%" + escape_search(search.strip()) + "%"
                conditions.append(
                    or_(
                        *(
                            col.ilike(pattern, escape="\\")
                            for col in (
                                model.table_name,
                                model.section,
                                cast(model.table_number, String),
                            )
                        )
                    )
                )
            filtered = select(model).where(*conditions).cte("table_filtered")
            totals = (
                select(func.count().label("total")).select_from(filtered).subquery()
            )
            subset = (
                select(filtered)
                .order_by(filtered.c.table_number, filtered.c.id)
                .offset((page - 1) * limit)
                .limit(limit)
                .subquery()
            )
            entity = aliased(model, subset)
            rows = (
                await self.db.execute(
                    select(entity, totals.c.total)
                    .select_from(totals.outerjoin(subset, true()))
                    .order_by(subset.c.table_number, subset.c.id)
                )
            ).all()
            total = rows[0][1]
            pages = (total + limit - 1) // limit
            return {
                "items": [table_payload(row) for row, _ in rows if row is not None],
                "page": page,
                "limit": limit,
                "total": total,
                "total_pages": pages,
                "has_next": page < pages,
                "has_previous": total > 0 and page > 1,
            }

    @staticmethod
    def qr_payload(row):
        if not valid_table_qr_token(row.qr_token):
            raise HTTPException(409, "Legacy QR identifier requires rotation")
        return {
            "table_id": str(row.id),
            "qr_token": row.qr_token,
            "qr_version": row.qr_version,
            "qr_rotated_at": row.qr_rotated_at,
            "customer_path": "/order/" + row.qr_token,
        }

    async def mutate(self, rid, tid, permission, changes):
        async with self.transaction(write=True):
            await self.authorize(rid, permission, write=True)
            row = await self.target(rid, tid)
            if (
                changes.get("is_active") is False
                or permission == TablePermission.ROTATE
            ):
                active = (
                    await self.db.execute(
                        select(func.count())
                        .select_from(TableSession)
                        .where(
                            TableSession.table_id == tid,
                            TableSession.status != "closed",
                        )
                    )
                ).scalar_one()
                if active:
                    raise HTTPException(409, "Table has an unfinished session")
            if permission == TablePermission.ROTATE:
                row.qr_token = generate_table_qr_token()
                row.qr_version += 1
                row.qr_rotated_at = datetime.now(UTC)
            else:
                for field, value in changes.items():
                    setattr(row, field, value)
            await self.db.flush()
            await self.db.refresh(row)
            return (
                self.qr_payload(row)
                if permission == TablePermission.ROTATE
                else table_payload(row)
            )
