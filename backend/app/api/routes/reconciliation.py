from datetime import date
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text

from app.api.routes.billing import Db, Uid, access, result
from app.services.reconciliation import bounds, csv_report, financial

router = APIRouter(
    prefix="/api/v1/restaurants/{rid}/payments/reconciliation",
    tags=["Reconciliation"],
)

LEDGER = """
WITH ledger AS (
 SELECT id, bill_id, actor_user_id, currency, method, amount, created_at,
        reference, 'payment' AS kind FROM public.payment_transactions
 WHERE restaurant_id = :rid
 UNION ALL
 SELECT id, bill_id, actor_user_id, currency, method, amount, created_at,
        reference, 'refund' AS kind FROM public.payment_refunds
 WHERE restaurant_id = :rid
), filtered AS (
 SELECT l.*, b.invoice_number,
        CAST(timezone(:zone, l.created_at) AS date) AS business_date
 FROM ledger l JOIN public.bills b ON b.id = l.bill_id AND b.restaurant_id = :rid
 WHERE l.created_at >= :start AND l.created_at < :end
 AND (CAST(:method AS text) IS NULL OR l.method = CAST(:method AS text))
 AND (CAST(:actor AS uuid) IS NULL OR l.actor_user_id = CAST(:actor AS uuid))
 AND (CAST(:invoice AS text) IS NULL OR b.invoice_number = CAST(:invoice AS text))
)
"""
TOTALS = """
 coalesce(sum(amount) FILTER (WHERE kind = 'payment'), 0) AS gross,
 coalesce(sum(amount) FILTER (WHERE kind = 'refund'), 0) AS refunds,
 sum(CASE WHEN kind = 'payment' THEN amount ELSE -amount END) AS net,
 count(*) AS transaction_count
"""
COLUMNS = (
    "id",
    "bill_id",
    "invoice_number",
    "actor_user_id",
    "currency",
    "method",
    "kind",
    "amount",
    "created_at",
    "business_date",
    "reference",
)


@router.get("/{report}")
async def reconcile(
    rid: UUID,
    report: Literal[
        "summary", "daily", "methods", "staff", "invoices", "transactions", "export"
    ],
    db: Db,
    uid: Uid,
    response: Response,
    start: date,
    end: date,
    method: Literal["cash", "upi", "debit_card", "credit_card", "bank_transfer"]
    | None = None,
    actor: UUID | None = None,
    invoice: str | None = None,
    offset: int = 0,
    limit: int = 50,
):
    if not 0 <= offset <= 100000 or not 1 <= limit <= 100:
        raise HTTPException(422, "Invalid pagination")
    try:
        await db.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        )
    except Exception:
        await db.rollback()
        raise
    async with access(db, rid, uid) as (restaurant, role):
        if role == "cashier":
            if report == "export":
                raise HTTPException(403, "Export permission denied")
            if report == "staff":
                if actor is not None and actor != uid:
                    raise HTTPException(403, "Staff permission denied")
                actor = uid
            elif actor is not None and actor != uid:
                raise HTTPException(403, "Staff permission denied")
        try:
            lower, upper = bounds(start, end, restaurant.timezone)
        except (ValueError, ZoneInfoNotFoundError, OverflowError):
            raise HTTPException(422, "Invalid reporting dates or timezone") from None
        args = dict(
            rid=rid,
            zone=restaurant.timezone,
            start=lower,
            end=upper,
            method=method,
            actor=actor,
            invoice=invoice,
            offset=offset,
            limit=limit + 1,
        )
        groups = {
            "summary": "currency",
            "daily": "currency, business_date",
            "methods": "currency, method",
            "staff": "currency, actor_user_id",
        }
        if report in groups:
            group = groups[report]
            sql = (
                LEDGER
                + f"SELECT {group}, {TOTALS} FROM filtered GROUP BY {group} ORDER BY {group}"
            )
        elif report == "invoices":
            if method is not None or actor is not None:
                raise HTTPException(
                    422, "Invoice report does not support method or staff filters"
                )
            sql = """
            SELECT b.id, b.invoice_number, b.currency, b.total,
                   coalesce(p.paid, 0) AS paid,
                   b.total - coalesce(p.paid, 0) AS outstanding,
                   CASE WHEN coalesce(p.paid, 0) = b.total THEN 'paid'
                        WHEN coalesce(p.paid, 0) = 0 THEN 'unpaid'
                        ELSE 'partial' END AS settlement_status
            FROM public.bills b LEFT JOIN LATERAL (
                SELECT sum(amount) AS paid FROM public.payment_transactions p
                WHERE p.restaurant_id = b.restaurant_id AND p.bill_id = b.id
            ) p ON true
            WHERE b.restaurant_id = :rid AND b.status = 'finalized'
              AND b.created_at >= :start AND b.created_at < :end
              AND (CAST(:invoice AS text) IS NULL OR b.invoice_number = CAST(:invoice AS text))
            ORDER BY b.created_at DESC, b.id
            """
        else:
            sql = (
                LEDGER
                + "SELECT "
                + ", ".join(COLUMNS)
                + " FROM filtered ORDER BY created_at DESC, kind, id"
            )
        if report == "export":
            args["limit"] = 10001
            args["offset"] = 0
        rows = (
            (await db.execute(text(sql + " LIMIT :limit OFFSET :offset"), args))
            .mappings()
            .all()
        )
        if report == "export":
            if len(rows) > 10000:
                raise HTTPException(422, "Export exceeds 10000 rows; narrow dates")
            return Response(
                csv_report(rows, COLUMNS),
                media_type="text/csv",
                headers={
                    "Content-Disposition": 'attachment; filename="reconciliation.csv"',
                    "Cache-Control": "no-store",
                },
            )
        data = {
            "items": [financial(row) for row in rows[:limit]],
            "has_more": len(rows) > limit,
            "start": start,
            "end": end,
            "timezone": restaurant.timezone,
        }
    return result(response, data)
