from uuid import uuid4

from sqlalchemy import select

from app.db.models import (
    KitchenSettings,
    KitchenStation,
    KitchenStationAssignment,
    KitchenTicket,
    KitchenTicketEvent,
    KitchenTicketItem,
    OrderStatus,
    OrderStatusHistory,
)
from app.services.customer_cart import fail, now

TRANSITIONS = {
    "pending": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"cancelled"},
    "cancelled": set(),
}


def route_station(item_id, category_id, items, categories, default, active):
    station = items.get(item_id, categories.get(category_id, default))
    if station not in active:
        fail(409, "No active kitchen route for order item")
    return station


def aggregate(states):
    if not states or all(s == "cancelled" for s in states):
        return "cancelled"
    if all(s in {"ready", "cancelled"} for s in states):
        return "ready"
    if any(s in {"preparing", "ready"} for s in states):
        return "preparing"
    return "pending"


def event(db, ticket, kind, uid=None, **details):
    db.add(
        KitchenTicketEvent(
            id=uuid4(),
            restaurant_id=ticket.restaurant_id,
            order_id=ticket.order_id,
            ticket_id=ticket.id,
            actor_user_id=uid,
            event_type=kind,
            details=details,
        )
    )


async def generate(db, order, lines):
    rid = order.restaurant_id
    stations = (
        await db.scalars(
            select(KitchenStation).where(KitchenStation.restaurant_id == rid)
        )
    ).all()
    assignments = (
        await db.scalars(
            select(KitchenStationAssignment).where(
                KitchenStationAssignment.restaurant_id == rid
            )
        )
    ).all()
    settings = await db.get(KitchenSettings, rid)
    if not stations and not assignments and settings is None:
        return
    active = {s.id for s in stations if s.is_active}
    items = {
        a.menu_item_id: a.station_id for a in assignments if a.menu_item_id is not None
    }
    categories = {
        a.category_id: a.station_id for a in assignments if a.category_id is not None
    }
    tickets = {}
    for line, menu in lines:
        station = route_station(
            menu.id,
            menu.category_id,
            items,
            categories,
            settings.default_station_id if settings else None,
            active,
        )
        if station not in tickets:
            t = KitchenTicket(
                id=uuid4(),
                restaurant_id=rid,
                order_id=order.id,
                station_id=station,
                status="pending",
                priority=0,
            )
            db.add(t)
            await db.flush()
            event(db, t, "created")
            tickets[station] = t
        db.add(
            KitchenTicketItem(
                id=uuid4(),
                restaurant_id=rid,
                order_id=order.id,
                ticket_id=tickets[station].id,
                order_item_id=line.id,
                status="pending",
            )
        )
    await db.flush()


async def tickets_for(db, order):
    return (
        await db.scalars(
            select(KitchenTicket)
            .where(
                KitchenTicket.restaurant_id == order.restaurant_id,
                KitchenTicket.order_id == order.id,
            )
            .order_by(KitchenTicket.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()


async def items_for(db, ticket):
    return (
        await db.scalars(
            select(KitchenTicketItem)
            .where(
                KitchenTicketItem.restaurant_id == ticket.restaurant_id,
                KitchenTicketItem.ticket_id == ticket.id,
            )
            .order_by(KitchenTicketItem.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()


def transition(row, status):
    if status not in TRANSITIONS[row.status]:
        fail(409, "Invalid kitchen transition")
    row.status = status
    row.updated_at = now()
    if isinstance(row, KitchenTicketItem):
        if status == "preparing":
            row.started_at = max(row.created_at, row.updated_at)
        if status == "ready":
            row.ready_at = max(row.started_at, row.updated_at)


async def sync_ticket(db, ticket, rows, uid):
    target = aggregate([r.status for r in rows])
    if target != ticket.status:
        if ticket.status == "pending" and target == "ready":
            transition(ticket, "preparing")
            await db.flush()
        transition(ticket, target)
        event(db, ticket, "status", uid, status=target)
        await db.flush()


async def sync_order(db, order, tickets, uid):
    target = aggregate([t.status for t in tickets])
    if order.status.value == "pending":
        return
    for old, new in [("accepted", "preparing"), ("preparing", "ready")]:
        if order.status.value == old and target in (
            {"preparing", "ready"} if new == "preparing" else {"ready"}
        ):
            order.status = OrderStatus(new)
            order.updated_at = now()
            db.add(
                OrderStatusHistory(
                    id=uuid4(),
                    restaurant_id=order.restaurant_id,
                    order_id=order.id,
                    previous_status=old,
                    new_status=new,
                    actor_type="staff",
                    changed_by=uid,
                )
            )
            await db.flush()


async def order_transition(db, order, status, uid):
    tickets = await tickets_for(db, order)
    if not tickets:
        return
    if status == "cancelled":
        for t in tickets:
            for row in await items_for(db, t):
                if row.status != "cancelled":
                    transition(row, "cancelled")
            if t.status != "cancelled":
                transition(t, "cancelled")
                event(db, t, "order_cancelled", uid)
    elif status == "preparing" and aggregate([t.status for t in tickets]) not in {
        "preparing",
        "ready",
    }:
        fail(409, "Kitchen preparation has not started")
    elif (
        status in {"ready", "served"}
        and aggregate([t.status for t in tickets]) != "ready"
    ):
        fail(409, "Kitchen preparation incomplete")
