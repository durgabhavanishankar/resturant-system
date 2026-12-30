"""Restaurant-scoped table operations. QR locators never authorize orders."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.core.table_permissions import TablePermission
from app.core.table_qr import valid_table_qr_token
from app.db.models import Restaurant, RestaurantTable
from app.db.session import get_db
from app.schemas.tables import (
    TableBulkCreate,
    TableCreate,
    TableStatusUpdate,
    TableUpdate,
)
from app.services.table_service import TableService, table_payload

router = APIRouter(prefix="/api/v1/restaurants/{restaurant_id}/tables", tags=["Tables"])
public_router = APIRouter(prefix="/api/v1/public/tables", tags=["Public tables"])
Db = Annotated[AsyncSession, Depends(get_db)]
Uid = Annotated[UUID, Depends(get_authenticated_user_id)]


def envelope(response: Response, data):
    response.headers["Cache-Control"] = "no-store"
    return {"status": "success", "message": "Table operation successful", "data": data}


@router.post("", status_code=201)
async def create(
    restaurant_id: UUID, body: TableCreate, db: Db, uid: Uid, response: Response
):
    return envelope(
        response, (await TableService(db, uid).create(restaurant_id, [body]))[0]
    )


@router.post("/bulk", status_code=201)
async def bulk(
    restaurant_id: UUID, body: TableBulkCreate, db: Db, uid: Uid, response: Response
):
    return envelope(
        response, await TableService(db, uid).create(restaurant_id, body.tables)
    )


@router.get("")
async def listing(
    restaurant_id: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    request: Request,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    status: Annotated[str, Query(pattern="^(active|inactive|all)$")] = "active",
    search: Annotated[str, Query(max_length=100)] = "",
):
    pairs = request.query_params.multi_items()
    if len(dict(pairs)) != len(pairs) or set(dict(pairs)) - {
        "page",
        "limit",
        "status",
        "search",
    }:
        raise HTTPException(422, "Invalid table query")
    return envelope(
        response,
        await TableService(db, uid).listing(restaurant_id, page, limit, status, search),
    )


@router.get("/summary")
async def summary(restaurant_id: UUID, db: Db, uid: Uid, response: Response):
    service = TableService(db, uid)
    async with service.transaction():
        await service.authorize(restaurant_id, TablePermission.VIEW)
        active, inactive = (
            await db.execute(
                select(
                    func.count().filter(RestaurantTable.is_active.is_(True)),
                    func.count().filter(RestaurantTable.is_active.is_(False)),
                ).where(RestaurantTable.restaurant_id == restaurant_id)
            )
        ).one()
        return envelope(
            response,
            {
                "total_tables": active + inactive,
                "active_tables": active,
                "inactive_tables": inactive,
            },
        )


@router.get("/{table_id}")
async def detail(
    restaurant_id: UUID, table_id: UUID, db: Db, uid: Uid, response: Response
):
    service = TableService(db, uid)
    async with service.transaction():
        await service.authorize(restaurant_id, TablePermission.VIEW)
        return envelope(
            response, table_payload(await service.target(restaurant_id, table_id))
        )


@router.patch("/{table_id}")
async def update(
    restaurant_id: UUID,
    table_id: UUID,
    body: TableUpdate,
    db: Db,
    uid: Uid,
    response: Response,
):
    return envelope(
        response,
        await TableService(db, uid).mutate(
            restaurant_id,
            table_id,
            TablePermission.EDIT,
            body.model_dump(exclude_unset=True),
        ),
    )


@router.patch("/{table_id}/status")
async def status_update(
    restaurant_id: UUID,
    table_id: UUID,
    body: TableStatusUpdate,
    db: Db,
    uid: Uid,
    response: Response,
):
    return envelope(
        response,
        await TableService(db, uid).mutate(
            restaurant_id, table_id, TablePermission.STATUS, body.model_dump()
        ),
    )


@router.get("/{table_id}/qr")
async def qr(restaurant_id: UUID, table_id: UUID, db: Db, uid: Uid, response: Response):
    service = TableService(db, uid)
    async with service.transaction():
        await service.authorize(restaurant_id, TablePermission.EDIT)
        row = await service.target(restaurant_id, table_id)
        return envelope(response, service.qr_payload(row))


@router.post("/{table_id}/qr/rotate")
async def rotate(
    restaurant_id: UUID, table_id: UUID, db: Db, uid: Uid, response: Response
):
    return envelope(
        response,
        await TableService(db, uid).mutate(
            restaurant_id, table_id, TablePermission.ROTATE, {}
        ),
    )


@public_router.get("/{token}")
async def resolve(token: str, db: Db, response: Response):
    if not valid_table_qr_token(token):
        raise HTTPException(404, "Table not found")
    async with TableService(db, None).transaction():
        row = (
            await db.execute(
                select(RestaurantTable, Restaurant.name)
                .join(Restaurant, Restaurant.id == RestaurantTable.restaurant_id)
                .where(
                    RestaurantTable.qr_token == token,
                    RestaurantTable.is_active.is_(True),
                    Restaurant.is_active.is_(True),
                )
            )
        ).one_or_none()
        if row is None:
            raise HTTPException(404, "Table not found")
        table, name = row
        return envelope(
            response,
            {
                "restaurant_name": name,
                "table_number": table.table_number,
                "table_name": table.table_name,
            },
        )
