from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.db.models import KitchenStation, KitchenStationAssignment
from app.db.session import get_db
from app.schemas.kitchen import (
    AssignmentCreate,
    AssignmentUpdate,
    SettingsUpdate,
    StationCreate,
    StationUpdate,
)
from app.services.kitchen import KitchenService
from app.services.menu_service import payload

router = APIRouter(
    prefix="/api/v1/restaurants/{restaurant_id}/kitchen", tags=["Kitchen"]
)
Db = Annotated[AsyncSession, Depends(get_db)]
Uid = Annotated[UUID, Depends(get_authenticated_user_id)]


def envelope(response, data):
    response.headers["Cache-Control"] = "no-store"
    return dict(status="success", message="Kitchen operation successful", data=data)


@router.get("/stations")
async def list_stations(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=False):
        data = await s.listing(KitchenStation, restaurant_id, page, limit)
    return envelope(response, data)


@router.post("/stations", status_code=201)
async def create_station(
    restaurant_id: UUID, db: Db, uid: Uid, response: Response, body: StationCreate
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=True):
        data = await s.save(KitchenStation(restaurant_id=restaurant_id, name=body.name))
    return envelope(response, data)


@router.get("/stations/{oid}")
async def get_station(
    restaurant_id: UUID, db: Db, uid: Uid, response: Response, oid: UUID
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=False):
        data = payload(await s.target(KitchenStation, restaurant_id, oid))
    return envelope(response, data)


@router.patch("/stations/{oid}")
async def update_station(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    oid: UUID,
    body: StationUpdate,
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=True):
        row = await s.target(KitchenStation, restaurant_id, oid)
        row.name = body.name
        row.updated_at = datetime.now(timezone.utc)
        data = await s.save(row)
    return envelope(response, data)


@router.post("/stations/{oid}/deactivate")
async def deactivate_station(
    restaurant_id: UUID, db: Db, uid: Uid, response: Response, oid: UUID
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=True):
        data = await s.deactivate(restaurant_id, oid)
    return envelope(response, data)


@router.get("/assignments")
async def list_assignments(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=False):
        data = await s.listing(KitchenStationAssignment, restaurant_id, page, limit)
    return envelope(response, data)


@router.post("/assignments", status_code=201)
async def create_assignment(
    restaurant_id: UUID, db: Db, uid: Uid, response: Response, body: AssignmentCreate
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=True):
        data = await s.assignment(restaurant_id, body)
    return envelope(response, data)


@router.patch("/assignments/{oid}")
async def update_assignment(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    oid: UUID,
    body: AssignmentUpdate,
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=True):
        row = await s.target(KitchenStationAssignment, restaurant_id, oid)
        await s.target(KitchenStation, restaurant_id, body.station_id, True)
        row.station_id = body.station_id
        data = await s.save(row)
    return envelope(response, data)


@router.delete("/assignments/{oid}")
async def delete_assignment(
    restaurant_id: UUID, db: Db, uid: Uid, response: Response, oid: UUID
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=True):
        row = await s.target(KitchenStationAssignment, restaurant_id, oid)
        await db.delete(row)
        data = {"id": oid}
    return envelope(response, data)


@router.get("/settings")
async def get_settings(restaurant_id: UUID, db: Db, uid: Uid, response: Response):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=False):
        data = await s.settings(restaurant_id)
    return envelope(response, data)


@router.patch("/settings")
async def update_settings(
    restaurant_id: UUID, db: Db, uid: Uid, response: Response, body: SettingsUpdate
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=True):
        data = await s.settings(restaurant_id, body)
    return envelope(response, data)


@router.post("/stations/{oid}/activate")
async def activate_station(
    restaurant_id: UUID, db: Db, uid: Uid, response: Response, oid: UUID
):
    s = KitchenService(db, uid)
    async with s.transaction(restaurant_id, write=True):
        row = await s.target(KitchenStation, restaurant_id, oid)
        row.is_active = True
        row.updated_at = datetime.now(timezone.utc)
        data = await s.save(row)
    return envelope(response, data)
