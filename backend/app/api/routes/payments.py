from base64 import b64encode
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.routes.billing import Db, Uid, access, result, target
from app.db.models import Bill, PaymentTransaction
from app.services.menu_service import payload
from app.services.payment_calculation import balance, money
from app.services.payment_receipt import receipt_id, render_receipt

router = APIRouter(prefix="/api/v1/restaurants/{rid}/payments", tags=["Payments"])


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    method: Literal["cash", "upi", "debit_card", "credit_card", "bank_transfer"]
    amount: Decimal
    cash_received: Decimal | None = None
    reference: str | None = Field(default=None, min_length=1, max_length=128)
    idempotency_key: str = Field(min_length=1, max_length=128)


async def paid_amount(db, rid, bid):
    return await db.scalar(
        select(func.coalesce(func.sum(PaymentTransaction.amount), 0)).where(
            PaymentTransaction.restaurant_id == rid, PaymentTransaction.bill_id == bid
        )
    )


@router.get("/bills/{bid}")
async def summary(rid: UUID, bid: UUID, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid):
        bill = await target(db, rid, bid)
        if bill.status != "finalized":
            raise HTTPException(409, "Finalize bill first")
        data = balance(bill.total, await paid_amount(db, rid, bid))
        data["currency"] = bill.currency
    return result(response, data)


@router.get("/bills/{bid}/transactions")
async def history(
    rid: UUID,
    bid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    offset: int = 0,
    limit: int = 50,
):
    if not 0 <= offset <= 100000 or not 1 <= limit <= 100:
        raise HTTPException(422, "Invalid pagination")
    async with access(db, rid, uid):
        await target(db, rid, bid)
        rows = await db.scalars(
            select(PaymentTransaction)
            .where(
                PaymentTransaction.restaurant_id == rid,
                PaymentTransaction.bill_id == bid,
            )
            .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id)
            .offset(offset)
            .limit(limit)
        )
        data = [payload(row) for row in rows]
    return result(response, data)


@router.post("/bills/{bid}/transactions", status_code=201)
async def record(
    rid: UUID, bid: UUID, body: Record, db: Db, uid: Uid, response: Response
):
    try:
        amount = money(body.amount)
        cash = money(body.cash_received) if body.cash_received is not None else None
        if (
            amount == 0
            or (
                body.method == "cash"
                and (cash is None or cash < amount or body.reference is not None)
            )
            or (body.method != "cash" and (cash is not None or not body.reference))
        ):
            raise ValueError("Invalid payment details")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    async with access(db, rid, uid, True):
        bill = await target(db, rid, bid)
        if bill.status != "finalized":
            raise HTTPException(409, "Finalize bill first")
        existing = await db.scalar(
            select(PaymentTransaction).where(
                PaymentTransaction.restaurant_id == rid,
                PaymentTransaction.idempotency_key == body.idempotency_key,
            )
        )
        if existing is not None:
            if (
                existing.bill_id,
                existing.method,
                existing.amount,
                existing.cash_received,
                existing.reference,
            ) != (bid, body.method, amount, cash, body.reference):
                raise HTTPException(409, "Idempotency key conflict")
            row = existing
            response.status_code = 200
        else:
            if amount > bill.total - await paid_amount(db, rid, bid):
                raise HTTPException(409, "Payment exceeds outstanding balance")
            row = PaymentTransaction(
                id=uuid4(),
                restaurant_id=rid,
                bill_id=bid,
                actor_user_id=uid,
                method=body.method,
                amount=amount,
                currency=bill.currency,
                cash_received=cash,
                reference=body.reference,
                idempotency_key=body.idempotency_key,
            )
            db.add(row)
            await db.flush()
            await db.refresh(row)
        data = payload(row)
        data["change"] = str(cash - amount) if cash is not None else None
        data["verification"] = "staff_recorded"
    return result(response, data)


@router.get("/transactions")
async def transaction_search(
    rid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    method: Literal["cash", "upi", "debit_card", "credit_card", "bank_transfer"]
    | None = None,
    invoice: str | None = None,
    reference: str | None = None,
    actor: UUID | None = None,
    created_from: datetime | None = None,
    created_before: datetime | None = None,
    offset: int = 0,
    limit: int = 50,
):
    if not 0 <= offset <= 100000 or not 1 <= limit <= 100:
        raise HTTPException(422, "Invalid pagination")
    for bound in (created_from, created_before):
        if bound is not None and bound.utcoffset() is None:
            raise HTTPException(422, "Date bounds require timezone")
    if created_from and created_before and created_from >= created_before:
        raise HTTPException(422, "Invalid date range")
    async with access(db, rid, uid):
        p = PaymentTransaction
        stmt = (
            select(p, Bill.invoice_number)
            .join(
                Bill, (Bill.id == p.bill_id) & (Bill.restaurant_id == p.restaurant_id)
            )
            .where(p.restaurant_id == rid)
        )
        for column, value in (
            (p.method, method),
            (Bill.invoice_number, invoice),
            (p.reference, reference),
            (p.actor_user_id, actor),
        ):
            if value is not None:
                stmt = stmt.where(column == value)
        if created_from is not None:
            stmt = stmt.where(p.created_at >= created_from)
        if created_before is not None:
            stmt = stmt.where(p.created_at < created_before)
        rows = (
            await db.execute(
                stmt.order_by(p.created_at.desc(), p.id).offset(offset).limit(limit + 1)
            )
        ).all()
        data = {
            "items": [
                dict(payload(row), invoice_number=number, receipt_id=receipt_id(row.id))
                for row, number in rows[:limit]
            ],
            "has_more": len(rows) > limit,
        }
    return result(response, data)


@router.get("/bills/{bid}/allocation")
async def allocation(rid: UUID, bid: UUID, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid):
        bill = await target(db, rid, bid)
        if bill.status != "finalized":
            raise HTTPException(409, "Finalize bill first")
        p = PaymentTransaction
        rows = (
            await db.execute(
                select(p.method, func.sum(p.amount), func.count(p.id))
                .where(p.restaurant_id == rid, p.bill_id == bid)
                .group_by(p.method)
                .order_by(p.method)
            )
        ).all()
        data = balance(bill.total, sum((row[1] for row in rows), Decimal(0)))
        data.update(
            currency=bill.currency,
            invoice_number=bill.invoice_number,
            methods=[
                {"method": method, "amount": str(amount), "count": count}
                for method, amount, count in rows
            ],
        )
    return result(response, data)


@router.get("/transactions/{tid}/receipt")
async def receipt(
    rid: UUID,
    tid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    paper: Literal["a4", "58", "80"] = "a4",
):
    async with access(db, rid, uid) as (restaurant, _):
        p = PaymentTransaction
        row = (
            await db.execute(
                select(p, Bill.invoice_number)
                .join(
                    Bill,
                    (Bill.id == p.bill_id) & (Bill.restaurant_id == p.restaurant_id),
                )
                .where(p.restaurant_id == rid, p.id == tid)
            )
        ).one_or_none()
        if row is None:
            raise HTTPException(404, "Payment not found")
        transaction, invoice = row
        data = payload(transaction)
        name = restaurant.name
    pdf = render_receipt(data, invoice, name, paper)
    return result(
        response,
        {
            "filename": receipt_id(tid) + ".pdf",
            "base64": b64encode(pdf).decode("ascii"),
        },
    )
