"""Invitation queries; token hashes never leave persistence."""

from sqlalchemy import select, update

from app.db.models import StaffInvitation
from app.repositories.staff_repository import StaffRepository


class StaffInvitationRepository(StaffRepository):
    async def get(self, rid, iid):
        return (
            await self.db.execute(
                select(StaffInvitation)
                .where(StaffInvitation.restaurant_id == rid, StaffInvitation.id == iid)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()

    async def by_hash(self, digest):
        return (
            await self.db.execute(
                select(StaffInvitation)
                .where(StaffInvitation.token_hash == digest)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()

    async def expire(self, rid, now):
        await self.db.execute(
            update(StaffInvitation)
            .where(
                StaffInvitation.restaurant_id == rid,
                StaffInvitation.status == "pending",
                StaffInvitation.expires_at <= now,
            )
            .values(status="expired")
        )

    async def pending(self, rid, email):
        return (
            await self.db.execute(
                select(StaffInvitation).where(
                    StaffInvitation.restaurant_id == rid,
                    StaffInvitation.email == email,
                    StaffInvitation.status == "pending",
                )
            )
        ).scalar_one_or_none()
