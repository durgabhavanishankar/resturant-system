"""Staff management API; redact validation input, including invitation secrets."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.restaurant_access import (
    extract_authenticated_user_id,
    get_authenticated_user_id,
)
from app.core.security import get_confirmed_email_user
from app.db.session import get_db
from app.schemas.api_response import APIResponse
from app.schemas.restaurant_membership import RestaurantMembershipResponse as Member
from app.schemas.staff import (
    StaffInvitationAccept,
    StaffInvitationCreate,
    StaffProfileUpdate,
    StaffRoleUpdate,
    StaffStatusUpdate,
)
from app.schemas.staff_audit import StaffAuditListQuery, StaffAuditListResponse
from app.schemas.staff_invitation import (
    StaffInvitationIssued,
    StaffInvitationListQuery,
    StaffInvitationListResponse,
    StaffInvitationResponse,
)
from app.schemas.staff_query import StaffListQuery, StaffListResponse
from app.schemas.staff_summary import StaffSummaryResponse
from app.services.staff_invitation_service import StaffInvitationService
from app.services.staff_service import StaffService


class SafeRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def safe(request):
            try:
                response = await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "Invalid staff request") from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return safe


router = APIRouter(
    prefix="/api/v1/restaurants/{restaurant_id}/staff",
    tags=["Staff"],
    route_class=SafeRoute,
)
accept_router = APIRouter(
    prefix="/api/v1/staff/invitations",
    tags=["Staff invitations"],
    route_class=SafeRoute,
)
Db = Annotated[AsyncSession, Depends(get_db)]
Uid = Annotated[UUID, Depends(get_authenticated_user_id)]


def query_dependency(model):
    async def parse(request: Request):
        pairs = request.query_params.multi_items()
        if len(dict(pairs)) != len(pairs):
            raise HTTPException(422, "Duplicate query parameter")
        try:
            return model.model_validate(dict(pairs))
        except ValidationError:
            raise HTTPException(422, "Invalid staff query") from None

    return parse


def envelope(data):
    return {"status": "success", "message": "Staff operation successful", "data": data}


@router.get("", response_model=APIResponse[StaffListResponse])
async def list_staff(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    query: Annotated[StaffListQuery, Depends(query_dependency(StaffListQuery))],
):
    return envelope(await StaffService(db, uid).list(restaurant_id, query))


@router.get("/summary", response_model=APIResponse[StaffSummaryResponse])
async def summary(restaurant_id: UUID, db: Db, uid: Uid):
    return envelope(await StaffService(db, uid).summary(restaurant_id))


@router.get("/audit-events", response_model=APIResponse[StaffAuditListResponse])
async def audit(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    query: Annotated[
        StaffAuditListQuery, Depends(query_dependency(StaffAuditListQuery))
    ],
):
    return envelope(await StaffService(db, uid).audit(restaurant_id, query))


@router.post(
    "/invitations", response_model=APIResponse[StaffInvitationIssued], status_code=201
)
async def invite(restaurant_id: UUID, data: StaffInvitationCreate, db: Db, uid: Uid):
    return envelope(await StaffInvitationService(db, uid).create(restaurant_id, data))


@router.get("/invitations", response_model=APIResponse[StaffInvitationListResponse])
async def invitations(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    query: Annotated[
        StaffInvitationListQuery, Depends(query_dependency(StaffInvitationListQuery))
    ],
):
    return envelope(
        await StaffInvitationService(db, uid).list_invitations(restaurant_id, query)
    )


@router.get(
    "/invitations/{invitation_id}", response_model=APIResponse[StaffInvitationResponse]
)
async def invitation(restaurant_id: UUID, invitation_id: UUID, db: Db, uid: Uid):
    return envelope(
        await StaffInvitationService(db, uid).get_invitation(
            restaurant_id, invitation_id
        )
    )


@router.post(
    "/invitations/{invitation_id}/revoke",
    response_model=APIResponse[StaffInvitationResponse],
)
async def revoke(restaurant_id: UUID, invitation_id: UUID, db: Db, uid: Uid):
    return envelope(
        await StaffInvitationService(db, uid).change_invitation(
            restaurant_id, invitation_id, False
        )
    )


@router.post(
    "/invitations/{invitation_id}/resend",
    response_model=APIResponse[StaffInvitationIssued],
)
async def resend(restaurant_id: UUID, invitation_id: UUID, db: Db, uid: Uid):
    return envelope(
        await StaffInvitationService(db, uid).change_invitation(
            restaurant_id, invitation_id, True
        )
    )


@router.get("/{staff_id}", response_model=APIResponse[Member])
async def member(restaurant_id: UUID, staff_id: UUID, db: Db, uid: Uid):
    return envelope(await StaffService(db, uid).get(restaurant_id, staff_id))


@router.patch("/{staff_id}", response_model=APIResponse[Member])
async def profile(
    restaurant_id: UUID, staff_id: UUID, data: StaffProfileUpdate, db: Db, uid: Uid
):
    return envelope(
        await StaffService(db, uid).mutate(
            restaurant_id, staff_id, "full_name", data.full_name
        )
    )


@router.patch("/{staff_id}/role", response_model=APIResponse[Member])
async def role(
    restaurant_id: UUID, staff_id: UUID, data: StaffRoleUpdate, db: Db, uid: Uid
):
    return envelope(
        await StaffService(db, uid).mutate(restaurant_id, staff_id, "role", data.role)
    )


@router.patch("/{staff_id}/status", response_model=APIResponse[Member])
async def status(
    restaurant_id: UUID, staff_id: UUID, data: StaffStatusUpdate, db: Db, uid: Uid
):
    return envelope(
        await StaffService(db, uid).mutate(
            restaurant_id, staff_id, "is_active", data.is_active
        )
    )


@accept_router.post("/accept", response_model=APIResponse[Member])
async def accept(
    data: StaffInvitationAccept,
    db: Db,
    user: Annotated[dict, Depends(get_confirmed_email_user)],
):
    return envelope(
        await StaffInvitationService(db, extract_authenticated_user_id(user)).accept(
            data, user["email"]
        )
    )
