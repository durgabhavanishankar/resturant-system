from decimal import Decimal
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.routes.customer_cart import Auth, Db, envelope, throttle
from app.api.routes.menu import Uid
from app.db.models import (
    MenuAddonGroup,
    MenuItem,
    MenuItemVariant,
    Order,
    OrderItem,
    OrderItemAddon,
    OrderStatus,
    OrderStatusHistory,
    Restaurant,
    RestaurantTable,
    StaffMember,
    TableSession,
)
from app.db.order_foundation import allocate_order_number
from app.services import customer_cart as c
from app.services import kitchen_tickets as kt

router = APIRouter(prefix="/api/v1", tags=["Ordering"])
TRANSITIONS = {
    "pending": {"accepted", "cancelled"},
    "accepted": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"served", "cancelled"},
    "served": set(),
    "cancelled": set(),
}


class Checkout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    idempotency_key: str = Field(
        min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"
    )


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected: Literal[
        "pending", "accepted", "preparing", "ready", "served", "cancelled"
    ]
    status: Literal["pending", "accepted", "preparing", "ready", "served", "cancelled"]
    reason: str | None = Field(default=None, max_length=500)


def allowed(role, old, new):
    if new not in TRANSITIONS.get(old, set()):
        return False
    return (
        role in {"owner", "admin", "manager"}
        or (role == "kitchen" and new in {"preparing", "ready"})
        or (role == "waiter" and new == "served")
    )


async def order_view(db, o):
    rows = (
        await db.scalars(
            select(OrderItem).where(
                OrderItem.order_id == o.id, OrderItem.restaurant_id == o.restaurant_id
            )
        )
    ).all()
    return {
        "id": o.id,
        "number": o.order_number,
        "status": o.status.value,
        "currency": o.currency,
        "subtotal": str(o.subtotal),
        "total": str(o.total_amount),
        "table_id": o.table_id,
        "items": [
            {
                "name": x.item_name,
                "variant": x.variant_name_snapshot,
                "quantity": x.quantity,
                "subtotal": str(x.subtotal),
                "instructions": x.instructions,
            }
            for x in rows
        ],
    }


@router.post("/public/orders", status_code=201)
async def checkout(
    body: Checkout,
    db: Db,
    request: Request,
    response: Response,
    authorization: Auth = None,
):
    throttle(request)
    async with db.begin():
        s, r = await c.authenticate(db, authorization)
        fingerprint = sha256(str(body.version).encode()).hexdigest()
        prior = await db.scalar(
            select(Order).where(
                Order.restaurant_id == s.restaurant_id,
                Order.customer_session_id == s.id,
                Order.idempotency_key == body.idempotency_key,
            )
        )
        if prior:
            if prior.request_fingerprint != fingerprint:
                c.fail(409, "Idempotency conflict")
            return envelope(response, await order_view(db, prior))
        cart = await c.active_cart(db, s, r.currency)
        c.check_version(cart, body.version)
        lines = await c.lines(db, cart)
        if not lines:
            c.fail(422, "Cart is empty")
        snapshots = []
        for line in lines:
            extras = await c.addons(db, cart, line)
            amounts, options = await c.price(
                db,
                r.id,
                line.menu_item_id,
                line.variant_id,
                [a.addon_option_id for a in extras],
                line.quantity,
            )
            if any(getattr(line, k) != v for k, v in amounts.items()) or {
                a.addon_option_id: a.price for a in extras
            } != {a.id: a.price for a in options}:
                c.fail(409, "Menu prices changed; refresh cart items")
            item = await db.get(MenuItem, line.menu_item_id)
            variant = (
                await db.get(MenuItemVariant, line.variant_id)
                if line.variant_id
                else None
            )
            snapshots.append((line, item, variant, options))
        total = sum((x.subtotal for x in lines), Decimal("0"))
        if total != cart.subtotal:
            c.fail(409, "Cart total mismatch")
        # A transaction advisory lock serializes table-session creation without upgrading shared table locks.
        from sqlalchemy import text

        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": str(s.table_id)},
        )
        ts = await db.scalar(
            select(TableSession)
            .where(
                TableSession.restaurant_id == r.id,
                TableSession.table_id == s.table_id,
                TableSession.status == "open",
            )
            .order_by(TableSession.opened_at)
            .limit(1)
        )
        if ts is None:
            ts = TableSession(
                id=uuid4(), restaurant_id=r.id, table_id=s.table_id, status="open"
            )
            db.add(ts)
            await db.flush()
        o = Order(
            id=uuid4(),
            restaurant_id=r.id,
            session_id=ts.id,
            table_id=s.table_id,
            customer_session_id=s.id,
            cart_id=cart.id,
            order_number=await allocate_order_number(db, r.id),
            currency=cart.currency,
            status=OrderStatus.pending,
            subtotal=total,
            total_amount=total,
            tax_amount=0,
            discount_amount=0,
            service_charge=0,
            idempotency_key=body.idempotency_key,
            request_fingerprint=fingerprint,
            placed_at=c.now(),
            updated_at=c.now(),
        )
        db.add(o)
        await db.flush()
        kitchen_lines = []
        for line, item, variant, options in snapshots:
            oi = OrderItem(
                id=uuid4(),
                restaurant_id=r.id,
                order_id=o.id,
                menu_item_id=item.id,
                item_name=item.name,
                variant_id=line.variant_id,
                variant_name_snapshot=variant.name if variant else None,
                quantity=line.quantity,
                unit_price=line.unit_price,
                base_price=line.base_price,
                addons_price=line.addons_price,
                subtotal=line.subtotal,
                instructions=line.special_instructions,
                line_status="pending",
            )
            db.add(oi)
            kitchen_lines.append((oi, item))
            await db.flush()
            for option in options:
                group = await db.get(MenuAddonGroup, option.group_id)
                db.add(
                    OrderItemAddon(
                        id=uuid4(),
                        restaurant_id=r.id,
                        order_item_id=oi.id,
                        menu_item_id=item.id,
                        addon_group_id=group.id,
                        addon_option_id=option.id,
                        price=option.price,
                        group_name_snapshot=group.name,
                        option_name_snapshot=option.name,
                    )
                )
        db.add(
            OrderStatusHistory(
                id=uuid4(),
                restaurant_id=r.id,
                order_id=o.id,
                new_status="pending",
                actor_type="customer",
            )
        )
        await kt.generate(db, o, kitchen_lines)
        converted_at = c.now()

        cart.status = "converted"
        cart.converted_at = converted_at
        cart.updated_at = converted_at

        await db.flush()
        return envelope(response, await order_view(db, o))


@router.get("/public/orders/{oid}")
async def track(
    oid: UUID, db: Db, request: Request, response: Response, authorization: Auth = None
):
    throttle(request)
    async with db.begin():
        s, _ = await c.authenticate(db, authorization)
        o = await db.scalar(
            select(Order).where(
                Order.id == oid,
                Order.restaurant_id == s.restaurant_id,
                Order.customer_session_id == s.id,
            )
        )
        if not o:
            c.fail(404, "Order not found")
        return envelope(response, await order_view(db, o))


async def actor(db, rid, uid):
    r = await db.scalar(
        select(Restaurant).where(Restaurant.id == rid).with_for_update(read=True)
    )
    a = await db.scalar(
        select(StaffMember)
        .where(
            StaffMember.restaurant_id == rid,
            StaffMember.user_id == uid,
            StaffMember.is_active.is_(True),
        )
        .with_for_update(read=True)
    )
    if not r or not a:
        c.fail(404, "Restaurant not found")
    return r, a


@router.get("/restaurants/{rid}/orders")
async def listing(rid: UUID, db: Db, uid: Uid, response: Response, offset: int = 0):
    if not 0 <= offset <= 100000:
        c.fail(422, "Invalid offset")
    async with db.begin():
        await actor(db, rid, uid)
        rows = (
            await db.scalars(
                select(Order)
                .where(Order.restaurant_id == rid, Order.cart_id.is_not(None))
                .order_by(Order.created_at.desc(), Order.id)
                .offset(offset)
                .limit(50)
            )
        ).all()
        return envelope(response, [await order_view(db, o) for o in rows])


@router.patch("/restaurants/{rid}/orders/{oid}/status")
async def change(
    rid: UUID, oid: UUID, body: Change, db: Db, uid: Uid, response: Response
):
    async with db.begin():
        r, a = await actor(db, rid, uid)
        if not r.is_active:
            c.fail(409, "Restaurant inactive")
        o = await db.scalar(
            select(Order)
            .where(
                Order.id == oid, Order.restaurant_id == rid, Order.cart_id.is_not(None)
            )
            .with_for_update()
        )
        if not o:
            c.fail(404, "Order not found")
        old = o.status.value
        if old != body.expected:
            c.fail(409, "Order status changed")
        if not allowed(a.role, old, body.status):
            c.fail(403, "Transition not permitted")
        if body.status == "cancelled" and not (body.reason or "").strip():
            c.fail(422, "Cancellation reason required")
        await kt.order_transition(db, o, body.status, uid)
        o.status = OrderStatus(body.status)
        o.updated_at = c.now()
        if body.status == "served":
            o.completed_at = c.now()
        if body.status == "cancelled":
            o.cancelled_at = c.now()
            o.cancellation_reason = body.reason
        db.add(
            OrderStatusHistory(
                id=uuid4(),
                restaurant_id=rid,
                order_id=oid,
                previous_status=old,
                new_status=body.status,
                actor_type="staff",
                changed_by=uid,
                reason=body.reason,
            )
        )
        await db.flush()
        return envelope(response, await order_view(db, o))


@router.get("/restaurants/{rid}/service-queue")
async def service_queue(
    rid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    status: Literal["ready", "served"] = "ready",
    offset: int = Query(0, ge=0, le=100000),
):
    async with db.begin():
        r, a = await actor(db, rid, uid)
        if a.role not in {"owner", "admin", "manager", "waiter"}:
            c.fail(403, "Service permission denied")
        if not r.is_active:
            c.fail(409, "Restaurant inactive")
        rows = (
            await db.execute(
                select(Order, RestaurantTable)
                .join(
                    RestaurantTable,
                    (RestaurantTable.id == Order.table_id)
                    & (RestaurantTable.restaurant_id == rid),
                )
                .where(
                    Order.restaurant_id == rid,
                    Order.cart_id.is_not(None),
                    Order.status == OrderStatus(status),
                )
                .order_by(
                    Order.updated_at.desc()
                    if status == "served"
                    else Order.updated_at.asc(),
                    Order.id,
                )
                .offset(offset)
                .limit(51)
            )
        ).all()
        result = []
        for order, table in rows[:50]:
            result.append(
                {
                    **await order_view(db, order),
                    "table_number": table.table_number,
                    "table_name": table.table_name,
                    "updated_at": order.updated_at,
                }
            )
        return envelope(response, {"items": result, "has_next": len(rows) > 50})
