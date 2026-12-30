import json
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.restaurant_access import get_authenticated_user_id
from app.db.models import Bill, BillEvent, BillingSettings, BillOrder, Order, OrderItem
from app.db.session import get_db
from app.repositories.staff_repository import StaffRepository
from app.services.billing_advanced import (
    calculate_mixed,
    financial_year,
    invoice_number,
)
from app.services.menu_service import payload

router = APIRouter(prefix="/api/v1/restaurants/{rid}/billing", tags=["Billing"])
Db = Annotated[AsyncSession, Depends(get_db)]
Uid = Annotated[UUID, Depends(get_authenticated_user_id)]


class Quote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_ids: list[UUID] = Field(min_length=1, max_length=50)
    discount: Decimal = Decimal(0)
    discount_percent: Decimal = Decimal(0)
    charge: Decimal = Decimal(0)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inclusive: bool
    classification: Literal["none", "intra", "inter"]
    item_rates: dict[UUID, Decimal] | None = None
    charge_rate: Decimal | None = None
    round_to_rupee: bool | None = None


@asynccontextmanager
async def access(db, rid, uid, write=False, manager=False):
    try:
        repo = StaffRepository(db)
        actor = await repo.membership(rid, uid)
        if actor is None or not actor.is_active:
            raise HTTPException(404, "Restaurant not found")
        restaurant = await repo.restaurant(rid, lock=write)
        actor = await repo.membership(rid, uid, lock=write)
        if restaurant is None or actor is None or not actor.is_active:
            raise HTTPException(404, "Restaurant not found")
        role = getattr(actor.role, "value", actor.role)
        if role not in (
            {"owner", "admin", "manager"}
            if manager
            else {"owner", "admin", "manager", "cashier"}
        ):
            raise HTTPException(403, "Billing permission denied")
        if not restaurant.is_active:
            raise HTTPException(409, "Restaurant inactive")
        yield restaurant, role
        if write:
            await db.commit()
        else:
            await db.rollback()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Billing conflict") from None
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(503, "Billing unavailable") from None
    except BaseException:
        await db.rollback()
        raise


def result(response, data):
    response.headers["Cache-Control"] = "no-store"
    return {"status": "success", "data": data}


async def snapshot(db, rid, restaurant, role, body):
    if len(set(body.order_ids)) != len(body.order_ids):
        raise HTTPException(422, "Duplicate order IDs")
    if role == "cashier" and (body.discount or body.discount_percent or body.charge):
        raise HTTPException(403, "Manager approval required for adjustments")
    orders = (
        await db.scalars(
            select(Order)
            .where(Order.restaurant_id == rid, Order.id.in_(body.order_ids))
            .order_by(Order.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    if len(orders) != len(body.order_ids):
        raise HTTPException(404, "Order not found")
    if await db.scalar(
        select(BillOrder.order_id)
        .where(BillOrder.restaurant_id == rid, BillOrder.order_id.in_(body.order_ids))
        .limit(1)
    ):
        raise HTTPException(409, "Order already reserved for billing")
    items = []
    line_inputs = []
    for order in orders:
        if (
            getattr(order.status, "value", order.status) != "served"
            or order.cart_id is None
            or order.currency != restaurant.currency
            or any((order.tax_amount, order.discount_amount, order.service_charge))
        ):
            raise HTTPException(409, "Order not eligible for billing")
        lines = (
            await db.scalars(
                select(OrderItem)
                .where(OrderItem.restaurant_id == rid, OrderItem.order_id == order.id)
                .order_by(OrderItem.id)
            )
        ).all()
        if (
            not lines
            or sum(x.subtotal for x in lines) != order.subtotal
            or order.total_amount != order.subtotal
        ):
            raise HTTPException(409, "Order totals inconsistent")
        for x in lines:
            items.append(
                dict(
                    menu_item_id=str(x.menu_item_id),
                    order_id=str(order.id),
                    id=str(x.id),
                    name=x.item_name,
                    quantity=x.quantity,
                    unit_price=str(x.unit_price),
                    subtotal=str(x.subtotal),
                )
            )
    settings = await db.get(BillingSettings, rid)
    if settings is None:
        raise HTTPException(409, "Configure billing first")
    rate = restaurant.tax_rate if restaurant.tax_enabled else Decimal(0)
    config = await financial_config(db, rid)
    for item in items:
        item_rate = (
            Decimal(config["item_rates"].get(item["menu_item_id"], str(rate)))
            if restaurant.tax_enabled
            else Decimal(0)
        )
        item["tax_rate"] = str(item_rate)
        line_inputs.append((Decimal(item["subtotal"]), item_rate))
    charge_rate = (
        Decimal(config["charge_rate"] or str(rate))
        if restaurant.tax_enabled
        else Decimal(0)
    )
    try:
        totals = calculate_mixed(
            line_inputs,
            discount=body.discount,
            discount_percent=body.discount_percent,
            charge=body.charge,
            charge_rate=charge_rate,
            inclusive=settings.inclusive,
            classification=settings.classification,
            round_to_rupee=config["round_to_rupee"],
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    for item, reduction in zip(items, totals["line_discounts"], strict=True):
        item["discount"] = str(reduction)
    return dict(
        items=items,
        order_ids=[str(x.id) for x in orders],
        currency=restaurant.currency,
        gstin=restaurant.gstin,
        tax_rate=str(rate),
        inclusive=settings.inclusive,
        classification=settings.classification,
        totals=json_financial(totals),
        financial_config=config,
    )


def json_financial(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list):
        return [json_financial(x) for x in value]
    if isinstance(value, dict):
        return {k: json_financial(v) for k, v in value.items()}
    return value


async def financial_config(db, rid):
    row = (
        (
            await db.execute(
                text(
                    "SELECT item_rates, charge_rate, round_to_rupee FROM billing_financial_config WHERE restaurant_id=:rid"
                ),
                {"rid": rid},
            )
        )
        .mappings()
        .one_or_none()
    )
    return (
        {
            "item_rates": row["item_rates"],
            "charge_rate": str(row["charge_rate"])
            if row["charge_rate"] is not None
            else None,
            "round_to_rupee": row["round_to_rupee"],
        }
        if row
        else {"item_rates": {}, "charge_rate": None, "round_to_rupee": False}
    )


@router.put("/settings")
async def settings(rid: UUID, body: Settings, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid, True, True) as (restaurant, _):
        row = await db.get(BillingSettings, rid)
        if row is None:
            row = BillingSettings(
                restaurant_id=rid,
                inclusive=body.inclusive,
                classification=body.classification,
            )
            db.add(row)
        else:
            row.inclusive = body.inclusive
            row.classification = body.classification
        config = await financial_config(db, rid)
        if body.item_rates is not None:
            if len(body.item_rates) > 1000:
                raise HTTPException(422, "Too many tax overrides")
            from app.db.models import MenuItem
            from app.services.billing_calculation import checked

            try:
                for rate in body.item_rates.values():
                    checked(rate, Decimal(100))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            ids = set(
                (
                    await db.scalars(
                        select(MenuItem.id).where(
                            MenuItem.restaurant_id == rid,
                            MenuItem.id.in_(body.item_rates),
                        )
                    )
                ).all()
            )
            if ids != set(body.item_rates):
                raise HTTPException(422, "Unknown menu item")
            config["item_rates"] = {str(k): str(v) for k, v in body.item_rates.items()}
        if "charge_rate" in body.model_fields_set:
            from app.services.billing_calculation import checked

            try:
                if body.charge_rate is not None:
                    checked(body.charge_rate, Decimal(100))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            config["charge_rate"] = (
                str(body.charge_rate) if body.charge_rate is not None else None
            )
        if body.round_to_rupee is not None:
            config["round_to_rupee"] = body.round_to_rupee
        if config["round_to_rupee"] and restaurant.currency != "INR":
            raise HTTPException(422, "Rupee rounding requires INR")
        await db.execute(
            text(
                """INSERT INTO billing_financial_config (restaurant_id,item_rates,charge_rate,round_to_rupee) VALUES (:rid,CAST(:rates AS jsonb),CAST(:charge AS numeric),:rounding) ON CONFLICT (restaurant_id) DO UPDATE SET item_rates=EXCLUDED.item_rates,charge_rate=EXCLUDED.charge_rate,round_to_rupee=EXCLUDED.round_to_rupee"""
            ),
            {
                "rid": rid,
                "rates": json.dumps(config["item_rates"]),
                "charge": config["charge_rate"],
                "rounding": config["round_to_rupee"],
            },
        )
        data = {
            "inclusive": body.inclusive,
            "classification": body.classification,
            **config,
        }
    return result(response, data)


@router.post("/quote")
async def quote(rid: UUID, body: Quote, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid) as (restaurant, role):
        data = await snapshot(db, rid, restaurant, role, body)
    return result(response, data)


@router.post("/bills", status_code=201)
async def create(rid: UUID, body: Quote, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid, True) as (restaurant, role):
        snap = await snapshot(db, rid, restaurant, role, body)
        row = Bill(
            id=uuid4(),
            restaurant_id=rid,
            actor_user_id=uid,
            status="draft",
            currency=restaurant.currency,
            snapshot=snap,
            total=Decimal(snap["totals"]["total"]),
        )
        db.add(row)
        await db.flush()
        for oid in body.order_ids:
            db.add(BillOrder(restaurant_id=rid, bill_id=row.id, order_id=oid))
        db.add(
            BillEvent(
                id=uuid4(),
                restaurant_id=rid,
                bill_id=row.id,
                actor_user_id=uid,
                action="created",
            )
        )
        await db.flush()
        await db.refresh(row)
        data = payload(row)
    return result(response, data)


async def target(db, rid, bid):
    row = await db.scalar(
        select(Bill)
        .where(Bill.restaurant_id == rid, Bill.id == bid)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise HTTPException(404, "Bill not found")
    return row


@router.get("/bills/{bid}")
async def detail(rid: UUID, bid: UUID, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid):
        data = payload(await target(db, rid, bid))
    return result(response, data)


@router.post("/bills/{bid}/finalize")
async def finalize(rid: UUID, bid: UUID, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid, True) as (restaurant, _):
        row = await target(db, rid, bid)
        if row.status == "draft":
            try:
                day = datetime.now(ZoneInfo(restaurant.timezone)).date()
            except ZoneInfoNotFoundError:
                raise HTTPException(409, "Invalid restaurant timezone") from None
            year = financial_year(day)
            number = await db.scalar(
                text(
                    """INSERT INTO billing_year_sequences (restaurant_id,financial_year,last_number) VALUES (:rid,:year,1) ON CONFLICT (restaurant_id,financial_year) DO UPDATE SET last_number=billing_year_sequences.last_number+1 RETURNING last_number"""
                ),
                {"rid": rid, "year": year},
            )
            row.invoice_number = invoice_number(day, number)
            row.status = "finalized"
            db.add(
                BillEvent(
                    id=uuid4(),
                    restaurant_id=rid,
                    bill_id=bid,
                    actor_user_id=uid,
                    action="finalized",
                )
            )
        elif row.status != "finalized":
            raise HTTPException(409, "Bill not finalizable")
        await db.flush()
        data = payload(row)
    return result(response, data)
