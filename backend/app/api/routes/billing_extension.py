from base64 import b64encode
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, Query, Response
from sqlalchemy import delete, select

from app.api.routes.billing import (
    Db,
    Uid,
    access,
    financial_config,
    result,
    router,
    target,
)
from app.db.models import (
    Bill,
    BillEvent,
    BillingSettings,
    BillOrder,
    Order,
    RestaurantTable,
)
from app.services.menu_service import payload

Page = Annotated[int, Query(ge=0, le=100000)]
Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("/settings")
async def get_settings(rid: UUID, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid) as (restaurant, _):
        row = await db.get(BillingSettings, rid)
        data = {
            "configured": row is not None,
            "inclusive": row.inclusive if row else None,
            "classification": row.classification if row else None,
            "tax_rate": str(restaurant.tax_rate if restaurant.tax_enabled else 0),
        }
        data.update(await financial_config(db, rid))
    return result(response, data)


@router.get("/eligible-orders")
async def eligible(
    rid: UUID, db: Db, uid: Uid, response: Response, offset: Page = 0, limit: Limit = 50
):
    async with access(db, rid, uid) as (restaurant, _):
        reserved = select(BillOrder.order_id).where(BillOrder.restaurant_id == rid)
        stmt = (
            select(Order)
            .where(
                Order.restaurant_id == rid,
                Order.status == "served",
                Order.cart_id.is_not(None),
                Order.currency == restaurant.currency,
                Order.tax_amount == 0,
                Order.discount_amount == 0,
                Order.service_charge == 0,
                Order.id.not_in(reserved),
            )
            .order_by(Order.id)
            .offset(offset)
            .limit(limit + 1)
        )
        rows = (await db.scalars(stmt)).all()
        tables = (
            await db.scalars(
                select(RestaurantTable).where(
                    RestaurantTable.restaurant_id == rid,
                    RestaurantTable.id.in_([x.table_id for x in rows[:limit]]),
                )
            )
        ).all()
        labels = {x.id: x.table_name or f"Table {x.table_number}" for x in tables}
        data = {
            "items": [
                dict(payload(x), table_label=labels.get(x.table_id))
                for x in rows[:limit]
            ],
            "has_more": len(rows) > limit,
        }
    return result(response, data)


@router.get("/bills")
async def list_bills(
    rid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    offset: Page = 0,
    limit: Limit = 50,
    status: Literal["draft", "finalized", "cancelled"] | None = None,
    invoice: Annotated[str | None, Query(max_length=32)] = None,
    created_from: datetime | None = None,
    created_before: datetime | None = None,
):
    async with access(db, rid, uid):
        stmt = select(Bill).where(Bill.restaurant_id == rid)
        for bound in (created_from, created_before):
            if bound is not None and bound.utcoffset() is None:
                raise HTTPException(422, "Date bounds require timezone")
        if created_from and created_before and created_from >= created_before:
            raise HTTPException(422, "Invalid date range")
        if created_from:
            stmt = stmt.where(Bill.created_at >= created_from)
        if created_before:
            stmt = stmt.where(Bill.created_at < created_before)
        if status is not None:
            stmt = stmt.where(Bill.status == status)
        if invoice is not None:
            stmt = stmt.where(Bill.invoice_number == invoice)
        rows = (
            await db.scalars(
                stmt.order_by(Bill.created_at.desc(), Bill.id)
                .offset(offset)
                .limit(limit + 1)
            )
        ).all()
        data = {
            "items": [payload(x) for x in rows[:limit]],
            "has_more": len(rows) > limit,
        }
    return result(response, data)


@router.post("/bills/{bid}/cancel")
async def cancel(rid: UUID, bid: UUID, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid, True, True):
        row = await target(db, rid, bid)
        if row.status == "draft":
            await db.execute(
                delete(BillOrder).where(
                    BillOrder.restaurant_id == rid, BillOrder.bill_id == bid
                )
            )
            row.status = "cancelled"
            db.add(
                BillEvent(
                    id=uuid4(),
                    restaurant_id=rid,
                    bill_id=bid,
                    actor_user_id=uid,
                    action="cancelled",
                )
            )
            await db.flush()
        elif row.status != "cancelled":
            raise HTTPException(409, "Finalized bill cannot be cancelled")
        data = payload(row)
    return result(response, data)


@router.get("/bills/{bid}/events")
async def events(
    rid: UUID,
    bid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    offset: Page = 0,
    limit: Limit = 50,
):
    async with access(db, rid, uid, manager=True):
        await target(db, rid, bid)
        rows = (
            await db.scalars(
                select(BillEvent)
                .where(BillEvent.restaurant_id == rid, BillEvent.bill_id == bid)
                .order_by(BillEvent.created_at.desc(), BillEvent.id)
                .offset(offset)
                .limit(limit + 1)
            )
        ).all()
        data = {
            "items": [payload(x) for x in rows[:limit]],
            "has_more": len(rows) > limit,
        }
    return result(response, data)


@router.get("/bills/{bid}/pdf")
async def invoice_pdf(
    rid: UUID,
    bid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    paper: Literal["a4", "58", "80"] = "a4",
):
    from app.services.billing_pdf import render_invoice

    async with access(db, rid, uid) as (restaurant, _):
        row = await target(db, rid, bid)
        if row.status != "finalized":
            raise HTTPException(409, "Only finalized invoices can be downloaded")
        data = payload(row)
        name = restaurant.name
        address = ", ".join(
            x
            for x in (
                restaurant.address_line_1,
                restaurant.address_line_2,
                restaurant.city,
                restaurant.state,
                restaurant.postal_code,
            )
            if x
        )
    pdf = render_invoice(data, name, address, paper)
    return result(
        response,
        {
            "filename": f"{data['invoice_number']}.pdf",
            "base64": b64encode(pdf).decode("ascii"),
        },
    )
