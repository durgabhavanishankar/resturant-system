"""Single-use invitation issuance and acceptance."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from app.core.staff_permissions import can_manage_role
from app.db.models import StaffInvitation, StaffMember, StaffRole
from app.repositories.staff_invitation_repository import StaffInvitationRepository
from app.schemas.restaurant_membership import RestaurantMembershipResponse
from app.schemas.staff_invitation import (
    StaffInvitationIssued,
    StaffInvitationListResponse,
    StaffInvitationResponse,
)
from app.services.staff_service import StaffService, fail


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def issue_token():
    token = secrets.token_urlsafe(32)
    return token, digest(token)


def normalize_email(email):
    return email.strip().casefold()


class StaffInvitationService(StaffService):
    def __init__(self, db, uid):
        super().__init__(db, uid)
        self.repo = StaffInvitationRepository(db)

    async def create(self, rid, data):
        async with self.transaction(write=True):
            actor = await self.authorize(rid, write=True)
            if not can_manage_role(actor, StaffRole(data.role)):
                fail(403, "Role assignment denied")
            now = datetime.now(UTC)
            await self.repo.expire(rid, now)
            email = normalize_email(data.email)
            if await self.repo.pending(rid, email):
                fail(409, "Pending invitation already exists")
            token, hashed = issue_token()
            row = await self.repo.save(
                StaffInvitation(
                    restaurant_id=rid,
                    email=email,
                    role=data.role,
                    token_hash=hashed,
                    status="pending",
                    invited_by=self.uid,
                    expires_at=now + timedelta(hours=48),
                )
            )
            self.repo.audit(
                rid,
                self.uid,
                "invited",
                invitation=row.id,
                after={"role": row.role, "status": "pending"},
            )
            return StaffInvitationIssued(
                invitation=StaffInvitationResponse.model_validate(row), token=token
            )

    @staticmethod
    def response(row, now):
        result = StaffInvitationResponse.model_validate(row)
        if result.status == "pending" and result.expires_at <= now:
            return result.model_copy(update={"status": "expired"})
        return result

    async def list_invitations(self, rid, query):
        async with self.transaction():
            await self.authorize(rid, admin=True)
            now = datetime.now(UTC)
            m = StaffInvitation
            conditions = {
                "all": (),
                "pending": (m.status == "pending", m.expires_at > now),
                "expired": (
                    (m.status == "expired")
                    | ((m.status == "pending") & (m.expires_at <= now)),
                ),
                "accepted": (m.status == "accepted",),
                "revoked": (m.status == "revoked",),
            }[query.status]
            rows, total = await self.repo.page(m, rid, query, conditions)
            return StaffInvitationListResponse.from_query(
                query=query, total=total, items=[self.response(x, now) for x in rows]
            )

    async def get_invitation(self, rid, iid):
        async with self.transaction():
            await self.authorize(rid, admin=True)
            row = await self.repo.get(rid, iid)
            if row is None:
                fail(404, "Invitation not found")
            return self.response(row, datetime.now(UTC))

    async def change_invitation(self, rid, iid, rotate):
        async with self.transaction(write=True):
            actor = await self.authorize(rid, write=True)
            row = await self.repo.get(rid, iid)
            if row is None:
                fail(404, "Invitation not found")
            if not can_manage_role(actor, StaffRole(row.role)):
                fail(403, "Role assignment denied")
            now = datetime.now(UTC)
            if row.status != "pending" or row.expires_at <= now:
                fail(409, "Invitation is no longer pending; create a new invitation")
            if rotate:
                token, row.token_hash = issue_token()
                row.expires_at = now + timedelta(hours=48)
                row.invited_by = self.uid
                action = "invitation_rotated"
            else:
                row.status = "revoked"
                row.revoked_at = now
                action = "invitation_revoked"
            await self.repo.save(row)
            self.repo.audit(
                rid,
                self.uid,
                action,
                invitation=row.id,
                before={"status": "pending"},
                after={"status": row.status},
            )
            result = StaffInvitationResponse.model_validate(row)
            return (
                StaffInvitationIssued(invitation=result, token=token)
                if rotate
                else result
            )

    async def accept(self, data, email):
        async with self.transaction(write=True):
            hashed = digest(data.token)
            row = await self.repo.by_hash(hashed)
            if row is None or row.email != normalize_email(email):
                fail(404, "Invitation not found")
            rid = row.restaurant_id
            restaurant = await self.repo.restaurant(rid, lock=True)
            row = await self.repo.by_hash(hashed)
            if row is None or row.email != normalize_email(email):
                fail(404, "Invitation not found")
            now = datetime.now(UTC)
            if (
                restaurant is None
                or not restaurant.is_active
                or row.status != "pending"
                or row.expires_at <= now
            ):
                fail(409, "Invitation is unavailable")
            inviter = await self.repo.membership(rid, row.invited_by)
            if (
                inviter is None
                or not inviter.is_active
                or not can_manage_role(StaffRole(inviter.role), StaffRole(row.role))
            ):
                fail(409, "Invitation is unavailable")
            if await self.repo.membership(rid, self.uid):
                fail(409, "Membership already exists; contact restaurant administrator")
            member = await self.repo.save(
                StaffMember(
                    restaurant_id=rid,
                    user_id=self.uid,
                    role=row.role,
                    full_name=data.full_name,
                    is_active=True,
                )
            )
            row.status = "accepted"
            row.accepted_by = self.uid
            row.accepted_at = now
            await self.repo.save(row)
            self.repo.audit(
                rid,
                self.uid,
                "invitation_accepted",
                member=member.id,
                invitation=row.id,
                before={"status": "pending"},
                after={"status": "accepted", "role": member.role},
            )
            return RestaurantMembershipResponse.model_validate(member)
