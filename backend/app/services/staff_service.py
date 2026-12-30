"""Staff operations, serialized per restaurant for consistent mutations."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.staff_permissions import can_change_role, can_manage_role, can_view_staff
from app.db.models import StaffAuditEvent, StaffInvitation, StaffMember, StaffRole
from app.repositories.staff_repository import StaffRepository
from app.schemas.restaurant_membership import RestaurantMembershipResponse
from app.schemas.staff_audit import StaffAuditListResponse, StaffAuditResponse
from app.schemas.staff_query import StaffListResponse
from app.schemas.staff_summary import StaffSummaryResponse


def fail(code, detail):
    raise HTTPException(code, detail)


class StaffService:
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
            fail(409, "Staff operation conflicts with existing data")
        except SQLAlchemyError:
            await self.db.rollback()
            fail(503, "Staff service unavailable; retry")
        except BaseException:
            await self.db.rollback()
            raise

    async def authorize(self, rid, write=False, admin=False):
        # Lock restaurant before reading actor for all staff writes.
        # Check membership first to avoid locking inaccessible tenants.
        actor = await self.repo.membership(rid, self.uid)
        if actor is None or not actor.is_active:
            fail(404, "Restaurant not found")
        restaurant = await self.repo.restaurant(rid, lock=write)
        if restaurant is None:
            fail(404, "Restaurant not found")
        await self.db.refresh(actor)
        if not actor.is_active:
            fail(404, "Restaurant not found")
        role = StaffRole(actor.role)
        if not can_view_staff(role) or (
            (admin or write) and role not in {StaffRole.owner, StaffRole.admin}
        ):
            fail(403, "Insufficient staff permissions")
        if write and not restaurant.is_active:
            fail(409, "Restaurant is inactive")
        return role

    async def list(self, rid, query):
        async with self.transaction():
            await self.authorize(rid)
            rows, total = await self.repo.list_staff(rid, query)
            return StaffListResponse.from_query(
                query=query,
                total=total,
                items=[RestaurantMembershipResponse.model_validate(x) for x in rows],
            )

    async def summary(self, rid):
        async with self.transaction():
            await self.authorize(rid)
            active, inactive = (
                await self.db.execute(
                    select(
                        func.count().filter(StaffMember.is_active.is_(True)),
                        func.count().filter(StaffMember.is_active.is_(False)),
                    ).where(StaffMember.restaurant_id == rid)
                )
            ).one()
            pending = (
                await self.db.execute(
                    select(func.count())
                    .select_from(StaffInvitation)
                    .where(
                        StaffInvitation.restaurant_id == rid,
                        StaffInvitation.status == "pending",
                        StaffInvitation.expires_at > datetime.now(UTC),
                    )
                )
            ).scalar_one()
            return StaffSummaryResponse(
                total_staff=active + inactive,
                active_staff=active,
                inactive_staff=inactive,
                pending_invitations=pending,
            )

    async def get(self, rid, sid):
        async with self.transaction():
            await self.authorize(rid)
            row = await self.repo.target(rid, sid)
            if row is None:
                fail(404, "Staff member not found")
            return RestaurantMembershipResponse.model_validate(row)

    async def mutate(self, rid, sid, field, value):
        async with self.transaction(write=True):
            actor = await self.authorize(rid, write=True)
            row = await self.repo.target(rid, sid)
            if row is None:
                fail(404, "Staff member not found")
            current = StaffRole(row.role)
            if not can_manage_role(actor, current) or row.user_id == self.uid:
                fail(403, "Protected staff membership")
            if field == "role" and not can_change_role(
                actor, current, StaffRole(value)
            ):
                fail(403, "Role assignment denied")
            action = {
                "full_name": "profile_updated",
                "role": "role_updated",
                "is_active": "status_updated",
            }[field]
            old = getattr(row, field)
            if old != value:
                setattr(row, field, value)
                await self.repo.save(row)
                self.repo.audit(
                    rid,
                    self.uid,
                    action,
                    member=row.id,
                    before={field: old},
                    after={field: value},
                )
            return RestaurantMembershipResponse.model_validate(row)

    async def audit(self, rid, query):
        async with self.transaction():
            await self.authorize(rid, admin=True)
            rows, total = await self.repo.page(StaffAuditEvent, rid, query)
            return StaffAuditListResponse.from_query(
                query=query,
                total=total,
                items=[StaffAuditResponse.model_validate(x) for x in rows],
            )
