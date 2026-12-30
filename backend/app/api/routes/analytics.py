"""Read-only restaurant analytics; monetary values grouped by currency."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes.billing import Db, Uid, access, result
from app.services.reconciliation import bounds, csv_report, financial

router = APIRouter(prefix="/api/v1/restaurants/{rid}/analytics", tags=["Analytics"])
Report = Literal[
    "overview",
    "sales",
    "revenue",
    "orders",
    "payments",
    "refunds",
    "reconciliation",
    "menu",
    "categories",
    "staff",
    "tables",
    "kitchen",
    "outstanding",
    "staff-orders",
    "table-turnover",
]
BILLS = """
SELECT b.currency, count(*) AS invoices, sum(b.total) AS billed,
 count(*) FILTER (WHERE f.finalized_at IS NULL) AS creation_date_fallback_count,
 sum(CAST(b.snapshot->'totals'->>'tax' AS numeric)) AS tax,
 sum(CAST(b.snapshot->'totals'->>'discount' AS numeric)) AS discount,
 count(*) FILTER (WHERE b.snapshot->'totals'->>'tax' IS NULL) AS missing_tax,
 count(*) FILTER (WHERE b.snapshot->'totals'->>'discount' IS NULL) AS missing_discount
FROM public.bills b LEFT JOIN LATERAL (SELECT min(e.created_at) AS finalized_at FROM public.bill_events e WHERE e.restaurant_id=b.restaurant_id AND e.bill_id=b.id AND e.action='finalized') f ON true WHERE b.restaurant_id=:rid AND b.status='finalized'
AND coalesce(f.finalized_at,b.created_at)>=:start AND coalesce(f.finalized_at,b.created_at)<:end
"""
LEDGER = """
WITH ledger AS (
 SELECT currency, method, actor_user_id, amount, created_at, 'payment' AS kind
 FROM public.payment_transactions WHERE restaurant_id=:rid
 UNION ALL
 SELECT currency, method, actor_user_id, amount, created_at, 'refund' AS kind
 FROM public.payment_refunds WHERE restaurant_id=:rid
)
SELECT {group}, coalesce(sum(amount) FILTER (WHERE kind='payment'),0) AS collections,
 coalesce(sum(amount) FILTER (WHERE kind='refund'),0) AS refunds,
 sum(CASE WHEN kind='payment' THEN amount ELSE -amount END) AS net_collections,
 count(*) AS entries FROM ledger WHERE created_at>=:start AND created_at<:end
GROUP BY {group} ORDER BY {group}
"""
ORDERS = """
SELECT CAST(status AS text) AS status, currency, count(*) AS orders,
 sum(total_amount) AS order_value FROM public.orders
 WHERE restaurant_id=:rid AND created_at>=:start AND created_at<:end
 GROUP BY status,currency ORDER BY status,currency
"""
MENU = """
SELECT {group}, o.currency, sum(i.quantity) AS quantity,
 sum(i.unit_price*i.quantity) AS ordered_value
 FROM public.order_items i JOIN public.orders o
 ON o.id=i.order_id AND o.restaurant_id=i.restaurant_id
 JOIN public.menu_items m ON m.id=i.menu_item_id AND m.restaurant_id=i.restaurant_id
 WHERE o.restaurant_id=:rid AND o.created_at>=:start AND o.created_at<:end
 AND o.status='served' AND i.line_status='served'
 GROUP BY {group},o.currency ORDER BY {group},o.currency
"""
QUERIES = {
    "outstanding": """SELECT b.currency, count(*) AS invoices, sum(b.total) AS billed,
 sum(coalesce(p.paid,0)) AS paid, sum(b.total-coalesce(p.paid,0)) AS outstanding,
 count(*) FILTER (WHERE coalesce(p.paid,0)=0 AND b.total>0) AS unpaid,
 count(*) FILTER (WHERE coalesce(p.paid,0)>0 AND p.paid<b.total) AS partial
 FROM public.bills b LEFT JOIN LATERAL (SELECT sum(amount) AS paid FROM public.payment_transactions p
 WHERE p.restaurant_id=b.restaurant_id AND p.bill_id=b.id) p ON true
 WHERE b.restaurant_id=:rid AND b.status='finalized' AND b.created_at>=:start AND b.created_at<:end
 GROUP BY b.currency ORDER BY b.currency""",
    "staff-orders": """SELECT changed_by AS actor_user_id, new_status, count(*) AS transitions,
 count(DISTINCT order_id) AS distinct_orders FROM public.order_status_history
 WHERE restaurant_id=:rid AND actor_type='staff' AND changed_by IS NOT NULL
 AND created_at>=:start AND created_at<:end GROUP BY changed_by,new_status ORDER BY changed_by,new_status""",
    "table-turnover": """SELECT table_id, count(*) AS customer_sessions,
 count(closed_at) AS closed_sessions,
 avg(extract(epoch FROM (closed_at-created_at))) AS mean_closed_session_seconds
 FROM public.customer_sessions WHERE restaurant_id=:rid AND created_at>=:start AND created_at<:end
 GROUP BY table_id ORDER BY table_id""",
    "sales": BILLS + " GROUP BY b.currency ORDER BY b.currency",
    "revenue": BILLS + " GROUP BY b.currency ORDER BY b.currency",
    "orders": ORDERS,
    "payments": LEDGER.format(group="currency, method"),
    "reconciliation": LEDGER.format(
        group="currency, CAST(timezone(:zone, created_at) AS date)"
    ),
    "staff": LEDGER.format(group="currency, actor_user_id"),
    "menu": MENU.format(group="i.menu_item_id, i.item_name"),
    "categories": MENU.format(group="m.category_id"),
    "refunds": """SELECT currency, reason, count(*) AS refunds, sum(amount) AS amount
 FROM public.payment_refunds WHERE restaurant_id=:rid AND created_at>=:start
 AND created_at<:end GROUP BY currency,reason ORDER BY currency,reason""",
    "tables": """SELECT table_id, count(*) AS sessions FROM public.table_sessions
 WHERE restaurant_id=:rid AND opened_at>=:start AND opened_at<:end
 GROUP BY table_id ORDER BY table_id""",
    "kitchen": """SELECT t.station_id, count(*) AS items,
 count(i.ready_at) AS completed_items,
 count(*) FILTER (WHERE i.ready_at IS NOT NULL AND i.ready_at-i.started_at <= make_interval(mins=>coalesce(k.target_minutes,20))) AS within_current_target,
 avg(extract(epoch FROM (i.ready_at-i.started_at))) AS mean_preparation_seconds
 FROM public.kitchen_ticket_items i JOIN public.kitchen_tickets t
 ON t.id=i.ticket_id AND t.restaurant_id=i.restaurant_id
 LEFT JOIN public.kitchen_settings k ON k.restaurant_id=i.restaurant_id
 WHERE i.restaurant_id=:rid AND i.created_at>=:start AND i.created_at<:end
 GROUP BY t.station_id ORDER BY t.station_id""",
}


async def rows(db, sql, args, limit, offset=0):
    values = await db.execute(
        text(sql + " LIMIT :limit OFFSET :offset"),
        dict(args, limit=limit, offset=offset),
    )
    return [financial(row) for row in values.mappings().all()]


@router.get("/{report}")
async def analytics(
    rid: UUID,
    report: Report,
    db: Db,
    uid: Uid,
    response: Response,
    start: date,
    end: date,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    export: bool = False,
    grain: Literal["total", "day", "week", "month"] = "total",
):
    if grain != "total" and report not in {"sales", "revenue"}:
        raise HTTPException(422, "Grain applies only to sales and revenue")
    if report == "overview" and (export or offset):
        raise HTTPException(422, "Overview does not support export or offset")
    try:
        await db.execute(
            text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        )
        await db.execute(text("SET LOCAL statement_timeout = '15s'"))
    except SQLAlchemyError:
        await db.rollback()
        raise HTTPException(503, "Analytics unavailable") from None
    async with access(db, rid, uid, manager=True) as (restaurant, _):
        try:
            lower, upper = bounds(start, end, restaurant.timezone)
        except (ValueError, OverflowError, ZoneInfoNotFoundError):
            raise HTTPException(422, "Invalid reporting dates or timezone") from None
        args = dict(rid=rid, start=lower, end=upper, zone=restaurant.timezone)
        data = dict(start=start, end=end, timezone=restaurant.timezone, report=report)
        data["grain"] = grain
        if report == "overview":
            data["outstanding"] = await rows(db, QUERIES["outstanding"], args, 10001)
            data["sales"] = await rows(db, QUERIES["sales"], args, 10001)
            data["collections"] = await rows(
                db, LEDGER.format(group="currency"), args, 10001
            )
            data["orders"] = await rows(db, ORDERS, args, 10001)
            if any(
                len(data[key]) > 10000
                for key in ("sales", "collections", "orders", "outstanding")
            ):
                raise HTTPException(422, "Overview exceeds reporting limit")
        else:
            sql = QUERIES[report]
            if grain != "total":
                bucket = "CAST(date_trunc(:grain, timezone(:zone, coalesce(f.finalized_at,b.created_at))) AS date)"
                sql = (
                    BILLS.replace(
                        "SELECT b.currency,",
                        f"SELECT {bucket} AS period, b.currency,",
                        1,
                    )
                    + " GROUP BY period,b.currency ORDER BY period,b.currency"
                )
                args["grain"] = grain
            items = await rows(
                db, sql, args, 10001 if export else limit + 1, 0 if export else offset
            )
            if export:
                if len(items) > 10000:
                    raise HTTPException(422, "Export exceeds 10000 rows")
                return Response(
                    csv_report(items, tuple(items[0]) if items else ()),
                    media_type="text/csv",
                    headers={
                        "Cache-Control": "no-store",
                        "Content-Disposition": f'attachment; filename="{report}.csv"',
                    },
                )
            data.update(items=items[:limit], has_more=len(items) > limit)
    return result(response, data)
