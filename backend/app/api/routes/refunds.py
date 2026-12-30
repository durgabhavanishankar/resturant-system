from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.routes.billing import Db, Uid, access, result
from app.db.models import PaymentRefund, PaymentTransaction
from app.services.menu_service import payload
from app.services.payment_calculation import money
from app.services.refund_calculation import refundable

router = APIRouter(prefix="/api/v1/restaurants/{rid}/payments", tags=["Refunds"])


class RefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    amount: Decimal
    reason: str = Field(min_length=1, max_length=500)
    reference: str | None = Field(default=None, min_length=1, max_length=128)
    idempotency_key: str = Field(min_length=1, max_length=128)


async def original(db, rid, tid, lock=False):
    query = select(PaymentTransaction).where(
        PaymentTransaction.restaurant_id == rid, PaymentTransaction.id == tid
    )
    if lock:
        query = query.with_for_update()
    row = await db.scalar(query)
    if row is None:
        raise HTTPException(404, "Payment not found")
    return row


async def refunded(db, rid, tid):
    return await db.scalar(
        select(func.coalesce(func.sum(PaymentRefund.amount), 0)).where(
            PaymentRefund.restaurant_id == rid, PaymentRefund.payment_id == tid
        )
    )


def details(row):
    return dict(payload(row), verification="staff_recorded")


@router.post("/transactions/{tid}/refunds", status_code=201)
async def record(
    rid: UUID, tid: UUID, body: RefundRequest, db: Db, uid: Uid, response: Response
):
    try:
        amount = money(body.amount)
        if amount == 0:
            raise ValueError("Refund must be positive")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    async with access(db, rid, uid, write=True, manager=True):
        payment = await original(db, rid, tid, True)
        if (payment.method == "cash") != (body.reference is None):
            raise HTTPException(
                422, "Cash refunds omit reference; external refunds require reference"
            )
        existing = await db.scalar(
            select(PaymentRefund).where(
                PaymentRefund.restaurant_id == rid,
                PaymentRefund.idempotency_key == body.idempotency_key,
            )
        )
        if existing is not None:
            if (
                existing.payment_id,
                existing.amount,
                existing.reason,
                existing.reference,
            ) != (tid, amount, body.reason, body.reference):
                raise HTTPException(409, "Idempotency key conflict")
            row = existing
            response.status_code = 200
        else:
            if amount > payment.amount - await refunded(db, rid, tid):
                raise HTTPException(409, "Refund exceeds refundable balance")
            row = PaymentRefund(
                id=uuid4(),
                restaurant_id=rid,
                payment_id=tid,
                bill_id=payment.bill_id,
                actor_user_id=uid,
                amount=amount,
                currency=payment.currency,
                method=payment.method,
                reason=body.reason,
                reference=body.reference,
                idempotency_key=body.idempotency_key,
            )
            db.add(row)
            await db.flush()
            await db.refresh(row)
        data = details(row)
    return result(response, data)


@router.get("/transactions/{tid}/refundable")
async def available(rid: UUID, tid: UUID, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid):
        payment = await original(db, rid, tid)
        data = refundable(payment.amount, await refunded(db, rid, tid))
        data["currency"] = payment.currency
    return result(response, data)


async def listing(db, rid, offset, limit, tid=None):
    if not 0 <= offset <= 100000 or not 1 <= limit <= 100:
        raise HTTPException(422, "Invalid pagination")
    query = select(PaymentRefund).where(PaymentRefund.restaurant_id == rid)
    if tid is not None:
        query = query.where(PaymentRefund.payment_id == tid)
    rows = (
        await db.scalars(
            query.order_by(PaymentRefund.created_at.desc(), PaymentRefund.id)
            .offset(offset)
            .limit(limit + 1)
        )
    ).all()
    return {
        "items": [details(row) for row in rows[:limit]],
        "has_more": len(rows) > limit,
    }


@router.get("/transactions/{tid}/refunds")
async def payment_history(
    rid: UUID,
    tid: UUID,
    db: Db,
    uid: Uid,
    response: Response,
    offset: int = 0,
    limit: int = 50,
):
    async with access(db, rid, uid):
        await original(db, rid, tid)
        data = await listing(db, rid, offset, limit, tid)
    return result(response, data)


@router.get("/refunds")
async def history(
    rid: UUID, db: Db, uid: Uid, response: Response, offset: int = 0, limit: int = 50
):
    async with access(db, rid, uid):
        data = await listing(db, rid, offset, limit)
    return result(response, data)


@router.get("/refunds/{refund_id}")
async def detail(rid: UUID, refund_id: UUID, db: Db, uid: Uid, response: Response):
    async with access(db, rid, uid):
        row = await db.scalar(
            select(PaymentRefund).where(
                PaymentRefund.restaurant_id == rid, PaymentRefund.id == refund_id
            )
        )
        if row is None:
            raise HTTPException(404, "Refund not found")
        data = details(row)
    return result(response, data)
