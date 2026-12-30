from collections import OrderedDict
from time import monotonic
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.customer_cart import Quantity, Selection, Version
from app.services import customer_cart as service

router = APIRouter(prefix="/api/v1/public", tags=["Customer cart"])
Db = Annotated[AsyncSession, Depends(get_db)]
Auth = Annotated[str | None, Header(alias="Authorization")]
_windows = OrderedDict()


def throttle(request, limit=120):
    key = (request.client.host if request.client else "unknown", limit)
    t = monotonic()
    start, count = _windows.get(key, (t, 0))
    if t - start >= 60:
        start, count = t, 0
    if count >= limit:
        service.fail(429, "Too many requests")
    _windows[key] = (start, count + 1)
    _windows.move_to_end(key)
    if len(_windows) > 10000:
        _windows.popitem(last=False)


def envelope(response, data):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return {"status": "success", "data": data}


@router.post("/tables/{token}/customer-sessions", status_code=201)
async def start(token: str, db: Db, request: Request, response: Response):
    throttle(request, 20)
    async with db.begin():
        data = await service.start(db, token)
    return envelope(response, data)


@router.get("/customer-session")
async def session(
    db: Db, request: Request, response: Response, authorization: Auth = None
):
    throttle(request)
    async with db.begin():
        s, _ = await service.authenticate(db, authorization)
        data = {"status": s.status, "expires_at": s.expires_at}
    return envelope(response, data)


@router.post("/customer-session/close")
async def close(
    db: Db, request: Request, response: Response, authorization: Auth = None
):
    throttle(request)
    async with db.begin():
        s, _ = await service.authenticate(db, authorization)
        cart = await db.scalar(
            service.select(service.Cart)
            .where(
                service.Cart.customer_session_id == s.id,
                service.Cart.restaurant_id == s.restaurant_id,
                service.Cart.status == "active",
            )
            .with_for_update()
        )
        if cart:
            cart.status = "abandoned"
            cart.updated_at = service.now()
        s.status = "closed"
        s.closed_at = s.updated_at = service.now()
    return envelope(response, {"status": "closed"})


@router.get("/cart")
async def get_cart(
    db: Db, request: Request, response: Response, authorization: Auth = None
):
    throttle(request)
    async with db.begin():
        s, r = await service.authenticate(db, authorization)
        data = await service.view(db, await service.active_cart(db, s, r.currency))
    return envelope(response, data)


@router.post("/cart")
async def create_cart(
    db: Db, request: Request, response: Response, authorization: Auth = None
):
    throttle(request)
    async with db.begin():
        s, r = await service.authenticate(db, authorization)
        data = await service.view(
            db, await service.active_cart(db, s, r.currency, create=True)
        )
    return envelope(response, data)


@router.post("/cart/items", status_code=201)
async def add(
    body: Selection,
    db: Db,
    request: Request,
    response: Response,
    authorization: Auth = None,
):
    throttle(request)
    async with db.begin():
        s, r = await service.authenticate(db, authorization)
        data = await service.add(db, await service.active_cart(db, s, r.currency), body)
    return envelope(response, data)


@router.patch("/cart/items/{line_id}")
async def quantity(
    line_id: UUID,
    body: Quantity,
    db: Db,
    request: Request,
    response: Response,
    authorization: Auth = None,
):
    throttle(request)
    async with db.begin():
        s, r = await service.authenticate(db, authorization)
        data = await service.quantity(
            db, await service.active_cart(db, s, r.currency), line_id, body
        )
    return envelope(response, data)


@router.post("/cart/items/{line_id}/remove")
async def remove(
    line_id: UUID,
    body: Version,
    db: Db,
    request: Request,
    response: Response,
    authorization: Auth = None,
):
    throttle(request)
    async with db.begin():
        s, r = await service.authenticate(db, authorization)
        data = await service.remove(
            db, await service.active_cart(db, s, r.currency), line_id, body.version
        )
    return envelope(response, data)


@router.post("/cart/clear")
async def clear(
    body: Version,
    db: Db,
    request: Request,
    response: Response,
    authorization: Auth = None,
):
    throttle(request)
    async with db.begin():
        s, r = await service.authenticate(db, authorization)
        data = await service.clear(
            db, await service.active_cart(db, s, r.currency), body.version
        )
    return envelope(response, data)


@router.post("/cart/abandon")
async def abandon(
    body: Version,
    db: Db,
    request: Request,
    response: Response,
    authorization: Auth = None,
):
    throttle(request)
    async with db.begin():
        s, r = await service.authenticate(db, authorization)
        cart = await service.active_cart(db, s, r.currency)
        service.check_version(cart, body.version)
        cart.status = "abandoned"
        data = await service.recalculate(db, cart)
    return envelope(response, data)
