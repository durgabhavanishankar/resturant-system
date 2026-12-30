from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.routes.customer_cart import Db, envelope
from app.api.routes.menu import Uid
from app.api.routes.ordering import actor
from app.db.models import (
    KitchenSettings,
    KitchenTicket,
    KitchenTicketEvent,
    KitchenTicketItem,
    Order,
    OrderItem,
    RestaurantTable,
)
from app.services import kitchen_tickets as kt
from app.services.customer_cart import fail, now
from app.services.menu_service import payload

router = APIRouter(prefix="/api/v1/restaurants/{rid}/kitchen", tags=["Kitchen"])
MANAGERS = {"owner", "admin", "manager"}


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected: Literal["pending", "preparing", "ready", "cancelled"]
    status: Literal["preparing", "ready"]


class Priority(BaseModel):
    model_config = ConfigDict(extra="forbid")
    priority: int = Field(ge=0, le=100, strict=True)


async def authorize(db, rid, uid, mode="read"):
    r, a = await actor(db, rid, uid)
    roles = MANAGERS | (
        {"kitchen", "waiter"}
        if mode == "read"
        else {"kitchen"}
        if mode == "prepare"
        else set()
    )
    if a.role not in roles:
        fail(403, "Kitchen permission denied")
    if not r.is_active:
        fail(409, "Restaurant inactive")


async def ticket(db, rid, tid):
    t = await db.scalar(
        select(KitchenTicket).where(
            KitchenTicket.restaurant_id == rid, KitchenTicket.id == tid
        )
    )
    if t is None:
        fail(404, "Kitchen ticket not found")
    return t


async def locked(db, rid, tid):
    t = await ticket(db, rid, tid)
    order = await db.scalar(
        select(Order)
        .where(Order.restaurant_id == rid, Order.id == t.order_id)
        .with_for_update()
    )
    tickets = await kt.tickets_for(db, order)
    t = next(x for x in tickets if x.id == tid)
    await db.refresh(t)
    if order.status.value in {"pending", "served", "cancelled"}:
        fail(409, "Order must be accepted and active")
    return order, tickets, t


@router.get("/tickets")
async def queue(
    rid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    station_id: UUID | None = None,
    status: Literal["pending", "preparing", "ready", "cancelled"] | None = None,
    offset: int = Query(0, ge=0, le=100000),
    limit: int = Query(50, ge=1, le=100),
):
    async with db.begin():
        await authorize(db, rid, uid)
        q = select(KitchenTicket).where(KitchenTicket.restaurant_id == rid)
        if station_id is not None:
            q = q.where(KitchenTicket.station_id == station_id)
        if status is not None:
            q = q.where(KitchenTicket.status == status)
        rows = (
            await db.scalars(
                q.order_by(
                    KitchenTicket.priority.desc(),
                    KitchenTicket.created_at,
                    KitchenTicket.id,
                )
                .offset(offset)
                .limit(limit)
            )
        ).all()
        return envelope(response, [payload(x) for x in rows])


@router.get("/tickets/{tid}")
async def detail(rid: UUID, tid: UUID, db: Db, uid: Uid, response: Response):
    async with db.begin():
        await authorize(db, rid, uid)
        return envelope(response, payload(await ticket(db, rid, tid)))


@router.get("/tickets/{tid}/items")
async def items(rid: UUID, tid: UUID, db: Db, uid: Uid, response: Response):
    async with db.begin():
        await authorize(db, rid, uid)
        await ticket(db, rid, tid)
        rows = (
            await db.execute(
                select(KitchenTicketItem, OrderItem)
                .join(
                    OrderItem,
                    (OrderItem.id == KitchenTicketItem.order_item_id)
                    & (OrderItem.restaurant_id == rid),
                )
                .where(
                    KitchenTicketItem.restaurant_id == rid,
                    KitchenTicketItem.ticket_id == tid,
                )
                .order_by(KitchenTicketItem.id)
            )
        ).all()
        return envelope(
            response,
            [
                {
                    **payload(x),
                    "name": y.item_name,
                    "quantity": y.quantity,
                    "instructions": y.instructions,
                    "variant": y.variant_name_snapshot,
                }
                for x, y in rows
            ],
        )


@router.patch("/tickets/{tid}/status")
async def change(
    rid: UUID, tid: UUID, body: Change, db: Db, uid: Uid, response: Response
):
    async with db.begin():
        await authorize(db, rid, uid, "prepare")
        order, tickets, t = await locked(db, rid, tid)
        if t.status != body.expected or body.status not in kt.TRANSITIONS[t.status]:
            fail(409, "Ticket status conflict")
        rows = await kt.items_for(db, t)
        for row in rows:
            if row.status in {"cancelled", "ready", body.status}:
                continue
            kt.transition(row, body.status)
            kt.event(db, t, "item_status", uid, item_id=str(row.id), status=body.status)
        await kt.sync_ticket(db, t, rows, uid)
        await kt.sync_order(db, order, tickets, uid)
        return envelope(response, payload(t))


@router.patch("/tickets/{tid}/items/{iid}/status")
async def item_change(
    rid: UUID, tid: UUID, iid: UUID, body: Change, db: Db, uid: Uid, response: Response
):
    async with db.begin():
        await authorize(db, rid, uid, "prepare")
        order, tickets, t = await locked(db, rid, tid)
        rows = await kt.items_for(db, t)
        row = next((x for x in rows if x.id == iid), None)
        if row is None:
            fail(404, "Ticket item not found")
        if row.status != body.expected:
            fail(409, "Item status conflict")
        kt.transition(row, body.status)
        kt.event(db, t, "item_status", uid, item_id=str(row.id), status=body.status)
        await kt.sync_ticket(db, t, rows, uid)
        await kt.sync_order(db, order, tickets, uid)
        return envelope(response, payload(row))


@router.patch("/tickets/{tid}/priority")
async def priority(
    rid: UUID, tid: UUID, body: Priority, db: Db, uid: Uid, response: Response
):
    async with db.begin():
        await authorize(db, rid, uid, "manage")
        _, _, t = await locked(db, rid, tid)
        if t.status not in {"pending", "preparing"}:
            fail(409, "Ticket is closed")
        old = t.priority
        t.priority = body.priority
        t.updated_at = now()
        kt.event(db, t, "priority", uid, previous=old, priority=body.priority)
        await db.flush()
        return envelope(response, payload(t))


@router.get("/tickets/{tid}/events")
async def events(
    rid: UUID,
    tid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    offset: int = Query(0, ge=0, le=100000),
):
    async with db.begin():
        await authorize(db, rid, uid, "manage")
        await ticket(db, rid, tid)
        rows = (
            await db.scalars(
                select(KitchenTicketEvent)
                .where(
                    KitchenTicketEvent.restaurant_id == rid,
                    KitchenTicketEvent.ticket_id == tid,
                )
                .order_by(KitchenTicketEvent.created_at, KitchenTicketEvent.id)
                .offset(offset)
                .limit(100)
            )
        ).all()
        return envelope(response, [payload(x) for x in rows])


@router.get("/summary")
async def summary(rid: UUID, db: Db, uid: Uid, response: Response):
    async with db.begin():
        await authorize(db, rid, uid)
        rows = (
            await db.execute(
                select(KitchenTicket.status, func.count())
                .where(KitchenTicket.restaurant_id == rid)
                .group_by(KitchenTicket.status)
            )
        ).all()
        return envelope(response, {s: dict(rows).get(s, 0) for s in kt.TRANSITIONS})


@router.get("/display")
async def display(
    rid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    station_id: UUID | None = None,
    offset: int = Query(0, ge=0, le=100000),
    limit: int = Query(50, ge=1, le=100),
):
    async with db.begin():
        await authorize(db, rid, uid)
        q = (
            select(KitchenTicket, Order)
            .join(
                Order,
                (Order.id == KitchenTicket.order_id) & (Order.restaurant_id == rid),
            )
            .where(
                KitchenTicket.restaurant_id == rid,
                Order.status.notin_(["served", "cancelled"]),
                KitchenTicket.status != "cancelled",
            )
        )
        if station_id is not None:
            q = q.where(KitchenTicket.station_id == station_id)
        rows = (
            await db.execute(
                q.order_by(
                    KitchenTicket.priority.desc(),
                    KitchenTicket.created_at,
                    KitchenTicket.id,
                )
                .offset(offset)
                .limit(limit + 1)
            )
        ).all()
        result = []
        for t, o in rows[:limit]:
            table = await db.scalar(
                select(RestaurantTable).where(
                    RestaurantTable.restaurant_id == rid,
                    RestaurantTable.id == o.table_id,
                )
            )
            lines = (
                await db.execute(
                    select(KitchenTicketItem, OrderItem)
                    .join(
                        OrderItem,
                        (OrderItem.id == KitchenTicketItem.order_item_id)
                        & (OrderItem.restaurant_id == rid),
                    )
                    .where(
                        KitchenTicketItem.restaurant_id == rid,
                        KitchenTicketItem.ticket_id == t.id,
                    )
                    .order_by(KitchenTicketItem.id)
                )
            ).all()
            result.append(
                {
                    **payload(t),
                    "number": o.order_number,
                    "table_id": o.table_id,
                    "table_number": table.table_number if table else None,
                    "table_name": table.table_name if table else None,
                    "order_status": o.status.value,
                    "items": [
                        {
                            **payload(x),
                            "name": y.item_name,
                            "quantity": y.quantity,
                            "instructions": y.instructions,
                            "variant": y.variant_name_snapshot,
                        }
                        for x, y in lines
                    ],
                }
            )
        return envelope(response, {"items": result, "has_next": len(rows) > limit})


@router.get("/workload")
async def workload(rid: UUID, db: Db, uid: Uid, response: Response):
    async with db.begin():
        await authorize(db, rid, uid)
        rows = (
            await db.execute(
                select(KitchenTicket.station_id, KitchenTicket.status, func.count())
                .join(
                    Order,
                    (Order.id == KitchenTicket.order_id) & (Order.restaurant_id == rid),
                )
                .where(
                    KitchenTicket.restaurant_id == rid,
                    Order.status.notin_(["served", "cancelled"]),
                    KitchenTicket.status != "cancelled",
                )
                .group_by(KitchenTicket.station_id, KitchenTicket.status)
            )
        ).all()
        return envelope(
            response, [dict(station_id=s, status=t, count=n) for s, t, n in rows]
        )


@router.get("/analytics")
async def analytics(rid: UUID, db: Db, uid: Uid, response: Response):
    async with db.begin():
        await authorize(db, rid, uid)
        settings = await db.get(KitchenSettings, rid)
        target = settings.target_minutes if settings else 20
        timing = (
            select(
                KitchenTicketItem.ticket_id.label("ticket_id"),
                func.min(KitchenTicketItem.started_at).label("started"),
                func.max(KitchenTicketItem.ready_at).label("finished"),
            )
            .where(KitchenTicketItem.restaurant_id == rid)
            .group_by(KitchenTicketItem.ticket_id)
            .subquery()
        )
        duration = func.extract("epoch", timing.c.finished - timing.c.started)
        completed = (
            (KitchenTicket.status == "ready")
            & timing.c.finished.is_not(None)
            & timing.c.started.is_not(None)
        )
        overdue = KitchenTicket.status.in_(["pending", "preparing"]) & (
            func.extract("epoch", func.now() - KitchenTicket.created_at) > target * 60
        )
        rows = (
            await db.execute(
                select(
                    KitchenTicket.station_id,
                    func.count().filter(completed),
                    func.avg(duration).filter(completed),
                    func.count().filter(overdue),
                    func.count().filter(completed & (duration > target * 60)),
                )
                .outerjoin(timing, timing.c.ticket_id == KitchenTicket.id)
                .where(KitchenTicket.restaurant_id == rid)
                .group_by(KitchenTicket.station_id)
            )
        ).all()
        return envelope(
            response,
            {
                "target_minutes": target,
                "stations": [
                    {
                        "station_id": sid,
                        "completed": count,
                        "average_seconds": float(avg) if avg is not None else None,
                        "overdue": late,
                        "completed_over_target": missed,
                    }
                    for sid, count, avg, late, missed in rows
                ],
            },
        )


@router.get("/audit")
async def audit(
    rid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    station_id: UUID | None = None,
    ticket_id: UUID | None = None,
    offset: int = Query(0, ge=0, le=100000),
):
    async with db.begin():
        await authorize(db, rid, uid, "manage")
        q = (
            select(KitchenTicketEvent)
            .join(
                KitchenTicket,
                (KitchenTicket.id == KitchenTicketEvent.ticket_id)
                & (KitchenTicket.restaurant_id == rid),
            )
            .where(KitchenTicketEvent.restaurant_id == rid)
        )
        if station_id is not None:
            q = q.where(KitchenTicket.station_id == station_id)
        if ticket_id is not None:
            q = q.where(KitchenTicketEvent.ticket_id == ticket_id)
        rows = (
            await db.scalars(
                q.order_by(KitchenTicketEvent.created_at.desc(), KitchenTicketEvent.id)
                .offset(offset)
                .limit(51)
            )
        ).all()
        return envelope(
            response,
            {"items": [payload(x) for x in rows[:50]], "has_next": len(rows) > 50},
        )
