"""Read-only QR-scoped customer menu; no order authorization."""

import re
from collections import OrderedDict
from time import monotonic
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import func, select

from app.api.routes.tables import Db
from app.core.table_qr import valid_table_qr_token
from app.db.models import (
    MenuAddonGroup,
    MenuAddonOption,
    MenuCategory,
    MenuItem,
    MenuItemImage,
    MenuItemVariant,
    Restaurant,
    RestaurantTable,
)
from app.schemas.menu_api import QuoteRequest
from app.services.menu_service import MenuService
from app.services.menu_storage import object_path, storage_request
from app.services.table_service import TableService

router = APIRouter(prefix="/api/v1/public/tables/{token}/menu", tags=["Public menu"])
_windows = OrderedDict()


def throttle(key, now):
    # Fixed window, bounded memory, per process. Use gateway limits in production.
    start, count = _windows.get(key, (now, 0))
    if now - start >= 60:
        start, count = now, 0
    if count >= 120:
        raise HTTPException(429, "Too many requests", headers={"Retry-After": "60"})
    _windows[key] = (start, count + 1)
    _windows.move_to_end(key)
    if len(_windows) > 10000:
        _windows.popitem(last=False)


async def resolve(db, token, request):
    throttle(request.client.host if request.client else "unknown", monotonic())
    if not valid_table_qr_token(token):
        raise HTTPException(404, "Menu unavailable")
    row = (
        await db.execute(
            select(RestaurantTable, Restaurant)
            .join(Restaurant, Restaurant.id == RestaurantTable.restaurant_id)
            .where(
                RestaurantTable.qr_token == token,
                RestaurantTable.is_active.is_(True),
                Restaurant.is_active.is_(True),
            )
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Menu unavailable")
    return row


def public(row, *fields):
    return {
        field: str(getattr(row, field)) if field == "price" else getattr(row, field)
        for field in fields
    }


def envelope(response, data):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return {"status": "success", "data": data}


def item_query(rid):
    return (
        select(MenuItem)
        .join(
            MenuCategory,
            (MenuCategory.id == MenuItem.category_id)
            & (MenuCategory.restaurant_id == MenuItem.restaurant_id),
        )
        .where(
            MenuItem.restaurant_id == rid,
            MenuItem.is_active.is_(True),
            MenuItem.is_available.is_(True),
            MenuCategory.is_active.is_(True),
        )
    )


async def item(db, rid, oid):
    row = await db.scalar(item_query(rid).where(MenuItem.id == oid))
    if row is None:
        raise HTTPException(404, "Item unavailable")
    return row


async def rows(db, model, rid, **filters):
    q = select(model).where(
        model.restaurant_id == rid,
        model.is_active.is_(True),
        *(getattr(model, k) == v for k, v in filters.items()),
    )
    return (await db.scalars(q.order_by(model.sort_order, model.id))).all()


async def categories(db, rid):
    return [
        public(r, "id", "name", "description")
        for r in await rows(db, MenuCategory, rid)
    ]


async def listing(db, rid, page, limit, category_id=None, search=""):
    q = item_query(rid)
    if category_id:
        q = q.where(MenuItem.category_id == category_id)
    if search:
        q = q.where(MenuItem.name.icontains(search, autoescape=True))
    total = await db.scalar(select(func.count()).select_from(q.subquery()))
    records = (
        await db.scalars(
            q.order_by(MenuItem.sort_order, MenuItem.id)
            .offset((page - 1) * limit)
            .limit(limit)
        )
    ).all()
    return {
        "items": [
            public(
                r, "id", "category_id", "name", "description", "price", "dietary_type"
            )
            for r in records
        ],
        "total": total,
        "page": page,
        "limit": limit,
    }


@router.get("")
async def menu(token: str, db: Db, request: Request, response: Response):
    async with TableService(db, None).transaction():
        table, restaurant = await resolve(db, token, request)
        return envelope(
            response,
            {
                "restaurant_name": restaurant.name,
                "currency": restaurant.currency,
                "table_number": table.table_number,
                "table_name": table.table_name,
                "categories": await categories(db, restaurant.id),
            },
        )


@router.get("/categories")
async def category_list(token: str, db: Db, request: Request, response: Response):
    async with TableService(db, None).transaction():
        _, restaurant = await resolve(db, token, request)
        return envelope(response, await categories(db, restaurant.id))


@router.get("/items")
async def item_list(
    token: str,
    db: Db,
    request: Request,
    response: Response,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    category_id: UUID | None = None,
    search: Annotated[str, Query(max_length=100)] = "",
):
    async with TableService(db, None).transaction():
        _, restaurant = await resolve(db, token, request)
        return envelope(
            response, await listing(db, restaurant.id, page, limit, category_id, search)
        )


@router.get("/items/{oid}")
async def detail(token: str, oid: UUID, db: Db, request: Request, response: Response):
    async with TableService(db, None).transaction():
        _, restaurant = await resolve(db, token, request)
        rid = restaurant.id
        row = await item(db, rid, oid)
        data = public(
            row, "id", "name", "description", "price", "dietary_type", "allergen_notes"
        )
        data["variants"] = [
            public(v, "id", "name", "price")
            for v in await rows(
                db, MenuItemVariant, rid, menu_item_id=oid, is_available=True
            )
        ]
        data["groups"] = []
        for group in await rows(db, MenuAddonGroup, rid, menu_item_id=oid):
            g = public(group, "id", "name", "min_selections", "max_selections")
            g["options"] = [
                public(o, "id", "name", "price")
                for o in await rows(
                    db, MenuAddonOption, rid, group_id=group.id, is_available=True
                )
            ]
            data["groups"].append(g)
        data["images"] = [
            public(i, "id", "alt_text")
            for i in await rows(db, MenuItemImage, rid, menu_item_id=oid)
        ]
        return envelope(response, data)


@router.post("/items/{oid}/quote")
async def quote(
    token: str,
    oid: UUID,
    body: QuoteRequest,
    db: Db,
    request: Request,
    response: Response,
):
    async with TableService(db, None).transaction():
        _, restaurant = await resolve(db, token, request)
        await item(db, restaurant.id, oid)
        return envelope(
            response, await MenuService(db, None).quote(restaurant.id, oid, body)
        )


@router.get("/images/{oid}")
async def image(token: str, oid: UUID, db: Db, request: Request):
    async with TableService(db, None).transaction():
        _, restaurant = await resolve(db, token, request)
        rid = restaurant.id
        row = await db.scalar(
            select(MenuItemImage).where(
                MenuItemImage.id == oid,
                MenuItemImage.restaurant_id == rid,
                MenuItemImage.is_active.is_(True),
            )
        )
        if row is None:
            raise HTTPException(404, "Image unavailable")
        await item(db, rid, row.menu_item_id)
        path = row.storage_path
        if not re.fullmatch(
            rf"{rid}/{row.menu_item_id}/[0-9a-f-]{{36}}\.(jpg|png)", path
        ):
            raise HTTPException(404, "Image unavailable")
        result = await storage_request(
            "GET", object_path(path).replace("object/", "object/authenticated/", 1)
        )
        png = path.endswith(".png")
        if len(result.content) > 5 * 1024 * 1024 or not result.content.startswith(
            b"\x89PNG\r\n\x1a\n" if png else b"\xff\xd8\xff"
        ):
            raise HTTPException(404, "Image unavailable")
        return Response(
            result.content,
            media_type="image/png" if png else "image/jpeg",
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            },
        )
