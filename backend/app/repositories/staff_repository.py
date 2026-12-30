"""Restaurant-scoped staff persistence; callers own transactions."""

from sqlalchemy import func, select, true
from sqlalchemy.orm import aliased

from app.db.models import Restaurant, StaffAuditEvent, StaffMember
from app.repositories.restaurant_repository import escape_search


class StaffRepository:
    def __init__(self, db):
        self.db = db

    async def restaurant(self, rid, lock=False):
        stmt = select(Restaurant).where(Restaurant.id == rid)
        if lock:
            stmt = stmt.with_for_update()
        return (
            await self.db.execute(stmt.execution_options(populate_existing=True))
        ).scalar_one_or_none()

    async def membership(self, rid, uid, lock=False):
        stmt = select(StaffMember).where(
            StaffMember.restaurant_id == rid, StaffMember.user_id == uid
        )
        if lock:
            stmt = stmt.with_for_update()
        return (
            await self.db.execute(stmt.execution_options(populate_existing=True))
        ).scalar_one_or_none()

    async def target(self, rid, sid):
        return (
            await self.db.execute(
                select(StaffMember)
                .where(StaffMember.restaurant_id == rid, StaffMember.id == sid)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()

    async def page(self, model, rid, query, conditions=(), order=None):
        predicates = (model.restaurant_id == rid, *conditions)
        filtered = select(model).where(*predicates).cte("staff_filtered")
        totals = select(func.count().label("total")).select_from(filtered).subquery()
        sort_name = "full_name" if order is not None else "created_at"
        sort = (
            filtered.c[sort_name].asc()
            if order is not None
            else filtered.c[sort_name].desc()
        )
        page = (
            select(filtered)
            .order_by(sort, filtered.c.id)
            .offset(query.offset)
            .limit(query.limit)
            .subquery()
        )
        entity = aliased(model, page)
        sort = (
            page.c[sort_name].asc() if order is not None else page.c[sort_name].desc()
        )
        rows = (
            await self.db.execute(
                select(totals.c.total, entity)
                .select_from(totals)
                .outerjoin(page, true())
                .order_by(sort, page.c.id)
            )
        ).all()
        return [row for _, row in rows if row is not None], int(rows[0][0])

    async def list_staff(self, rid, query):
        conditions = []
        if query.role != "all":
            conditions.append(StaffMember.role == query.role)
        if query.status != "all":
            conditions.append(StaffMember.is_active.is_(query.status == "active"))
        if query.search:
            conditions.append(
                StaffMember.full_name.ilike(
                    f"%{escape_search(query.search)}%", escape="\\"
                )
            )
        return await self.page(
            StaffMember, rid, query, conditions, StaffMember.full_name.asc()
        )

    async def save(self, row):
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        return row

    def audit(
        self, rid, uid, action, *, member=None, invitation=None, before=None, after=None
    ):
        self.db.add(
            StaffAuditEvent(
                restaurant_id=rid,
                actor_user_id=uid,
                action=action,
                target_membership_id=member,
                invitation_id=invitation,
                previous_values=before,
                new_values=after,
            )
        )
