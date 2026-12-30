import hashlib
import json
import os
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


async def fingerprint(conn):
    result = await conn.execute(
        text("""
            SELECT
                id::text AS id,
                restaurant_id::text AS restaurant_id,
                bill_id::text AS bill_id,
                actor_user_id::text AS actor_user_id,
                method,
                currency,
                amount::text AS amount,
                cash_received::text AS cash_received,
                reference,
                idempotency_key,
                extract(epoch FROM created_at)::text
                    AS created_at_epoch
            FROM public.payment_transactions
            ORDER BY id
        """)
    )

    records = [dict(row) for row in result.mappings()]

    canonical = json.dumps(
        records,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    return len(records), hashlib.sha256(canonical).hexdigest()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_payment_database_security():
    if (
        os.getenv("RESTAURANT_LIVE_TESTS") != "1"
        or os.getenv("PHASE71_DISPOSABLE_CONFIRMED") != "1"
    ):
        pytest.skip("Disposable database confirmation required")

    engine = create_async_engine(
        get_settings().database_url,
        poolclass=NullPool,
    )

    checks = []

    def passed(message):
        checks.append(message)
        print(f"PASS [{len(checks):03d}]: {message}")

    try:
        async with engine.connect() as conn:
            transaction = await conn.begin()

            try:
                await conn.execute(text("SET LOCAL lock_timeout = '10s'"))

                await conn.execute(text("SET LOCAL statement_timeout = '30s'"))

                revision = await conn.scalar(
                    text("SELECT version_num FROM alembic_version")
                )

                assert revision == "94af09d1c901"
                passed("Financial hardening revision verified")

                baseline = await fingerprint(conn)
                baseline_count, baseline_digest = baseline

                passed("Current historical ledger baseline captured")

                rid = uuid4()
                foreign_rid = uuid4()
                actor = uuid4()
                currency = "INR"

                for restaurant in (rid, foreign_rid):
                    await conn.execute(
                        text("""
                            INSERT INTO public.restaurants (
                                id,
                                name,
                                slug,
                                currency,
                                is_active
                            )
                            VALUES (
                                :id,
                                'Phase 93 Financial Security',
                                :slug,
                                :currency,
                                true
                            )
                        """),
                        {
                            "id": restaurant,
                            "slug": "p93s-" + restaurant.hex,
                            "currency": currency,
                        },
                    )

                fixture_count = await conn.scalar(
                    text("""
                        SELECT count(*)
                        FROM public.restaurants
                        WHERE id IN (:rid, :foreign_rid)
                    """),
                    {
                        "rid": rid,
                        "foreign_rid": foreign_rid,
                    },
                )

                assert fixture_count == 2

                passed("Independent restaurant fixtures created")

                async def bill(
                    total=Decimal("100.00"),
                    finalized=True,
                    restaurant=None,
                ):
                    bid = uuid4()

                    restaurant = restaurant or rid

                    await conn.execute(
                        text("""
                            INSERT INTO public.bills (
                                id,
                                restaurant_id,
                                actor_user_id,
                                status,
                                currency,
                                snapshot,
                                total
                            )
                            VALUES (
                                :id,
                                :rid,
                                :actor,
                                'draft',
                                :currency,
                                CAST('{}' AS jsonb),
                                :total
                            )
                        """),
                        {
                            "id": bid,
                            "rid": restaurant,
                            "actor": actor,
                            "currency": currency,
                            "total": total,
                        },
                    )

                    if finalized:
                        await conn.execute(
                            text("""
                                UPDATE public.bills
                                SET
                                    status = 'finalized',
                                    invoice_number = :invoice
                                WHERE id = :id
                                  AND restaurant_id = :rid
                            """),
                            {
                                "id": bid,
                                "rid": restaurant,
                                "invoice": ("S92-" + uuid4().hex[:24]),
                            },
                        )

                    return bid

                main_bill = await bill()
                draft_bill = await bill(finalized=False)
                foreign_bill = await bill(restaurant=foreign_rid)

                passed("Transactional invoice fixtures created")

                insert_sql = """
                    INSERT INTO public.payment_transactions (
                        id,
                        restaurant_id,
                        bill_id,
                        actor_user_id,
                        method,
                        currency,
                        amount,
                        cash_received,
                        reference,
                        idempotency_key
                    )
                    VALUES (
                        :id,
                        :restaurant_id,
                        :bill_id,
                        :actor_user_id,
                        :method,
                        :currency,
                        :amount,
                        :cash_received,
                        :reference,
                        :idempotency_key
                    )
                """

                def payment(**changes):
                    values = {
                        "id": uuid4(),
                        "restaurant_id": rid,
                        "bill_id": main_bill,
                        "actor_user_id": actor,
                        "method": "cash",
                        "currency": currency,
                        "amount": Decimal("10.00"),
                        "cash_received": Decimal("20.00"),
                        "reference": None,
                        "idempotency_key": uuid4().hex,
                    }

                    values.update(changes)

                    return values

                async def reject(
                    label,
                    sql,
                    params=None,
                    codes=("23514",),
                    constraint=None,
                    message=None,
                ):
                    savepoint = await conn.begin_nested()

                    try:
                        await conn.execute(
                            text(sql),
                            params or {},
                        )

                    except DBAPIError as exc:
                        original = exc.orig

                        code = getattr(
                            original,
                            "sqlstate",
                            None,
                        )

                        if code is None:
                            code = getattr(
                                original,
                                "pgcode",
                                None,
                            )

                        detail = str(original)

                        assert code in codes, (
                            label,
                            code,
                            detail,
                        )

                        if constraint is not None:
                            assert constraint in detail, (
                                label,
                                detail,
                            )

                        if message is not None:
                            assert message in detail, (
                                label,
                                detail,
                            )

                    else:
                        raise AssertionError(f"Unexpectedly accepted: {label}")

                    finally:
                        await savepoint.rollback()

                    passed(f"{label} [{code}]")

                async def reject_payment(
                    label,
                    changes,
                    codes=("23514",),
                    constraint=None,
                    message=None,
                ):
                    await reject(
                        label,
                        insert_sql,
                        payment(**changes),
                        codes,
                        constraint,
                        message,
                    )

                await reject_payment(
                    "NaN payment amount rejected",
                    {
                        "amount": Decimal("NaN"),
                        "cash_received": Decimal("NaN"),
                    },
                    ("23514", "P0001"),
                )

                for value in ("Infinity", "-Infinity"):
                    await reject_payment(
                        f"{value} payment amount rejected",
                        {"amount": Decimal(value)},
                        ("22003", "23514", "P0001"),
                    )

                await reject_payment(
                    "NaN cash received rejected",
                    {"cash_received": Decimal("NaN")},
                    constraint="ck92_cash_finite",
                )

                for value in ("Infinity", "-Infinity"):
                    await reject_payment(
                        f"{value} cash received rejected",
                        {"cash_received": Decimal(value)},
                        ("22003", "23514"),
                    )

                await reject_payment(
                    "Zero payment rejected",
                    {"amount": Decimal("0")},
                )

                await reject_payment(
                    "Negative payment rejected",
                    {"amount": Decimal("-1")},
                )

                await reject_payment(
                    "Missing cash received rejected",
                    {"cash_received": None},
                )

                await reject_payment(
                    "Insufficient cash received rejected",
                    {"cash_received": Decimal("9.99")},
                )

                for label, value in (
                    ("Leading space", " key"),
                    ("Trailing space", "key "),
                    ("Leading tab", "\tkey"),
                    ("Trailing newline", "key\n"),
                    ("Whitespace only", "\t"),
                ):
                    await reject_payment(
                        f"{label} idempotency key rejected",
                        {"idempotency_key": value},
                        constraint="ck92_key_normalized",
                    )

                await reject_payment(
                    "Empty idempotency key rejected",
                    {"idempotency_key": ""},
                )

                for label, value in (
                    ("Leading space", " reference"),
                    ("Trailing space", "reference "),
                    ("Leading tab", "\treference"),
                    ("Trailing newline", "reference\n"),
                    ("Whitespace only", "\t"),
                ):
                    await reject_payment(
                        f"{label} digital reference rejected",
                        {
                            "method": "upi",
                            "cash_received": None,
                            "reference": value,
                        },
                        constraint="ck92_reference_normalized",
                    )

                await reject_payment(
                    "Empty digital reference rejected",
                    {
                        "method": "upi",
                        "cash_received": None,
                        "reference": "",
                    },
                )

                await reject_payment(
                    "Missing digital reference rejected",
                    {
                        "method": "upi",
                        "cash_received": None,
                        "reference": None,
                    },
                )

                await reject_payment(
                    "Draft invoice payment rejected",
                    {"bill_id": draft_bill},
                    ("P0001",),
                    message="Invalid payment bill",
                )

                await reject_payment(
                    "Cross-tenant invoice payment rejected",
                    {"bill_id": foreign_bill},
                    ("P0001",),
                    message="Invalid payment bill",
                )

                other_currency = "USD" if currency != "USD" else "INR"

                await reject_payment(
                    "Invoice currency mismatch rejected",
                    {"currency": other_currency},
                    ("P0001",),
                    message="Invalid payment bill",
                )

                nan_bill = await bill(total=Decimal("NaN"))

                await reject_payment(
                    "Non-finite invoice total rejected",
                    {"bill_id": nan_bill},
                    ("P0001",),
                    message="Non-finite invoice total",
                )

                cash = payment(
                    amount=Decimal("20.00"),
                    cash_received=Decimal("50.00"),
                )

                await conn.execute(
                    text(insert_sql),
                    cash,
                )

                passed("Valid cash payment accepted")

                for method in (
                    "upi",
                    "debit_card",
                    "credit_card",
                    "bank_transfer",
                ):
                    digital = payment(
                        method=method,
                        cash_received=None,
                        reference=uuid4().hex,
                    )

                    await conn.execute(
                        text(insert_sql),
                        digital,
                    )

                    passed(f"Valid {method} payment accepted")

                await reject_payment(
                    "Duplicate idempotency key rejected",
                    {"idempotency_key": (cash["idempotency_key"])},
                    ("23505",),
                    constraint="uq91_payment_key",
                )

                await reject_payment(
                    "Duplicate digital reference rejected",
                    {
                        "method": digital["method"],
                        "cash_received": None,
                        "reference": digital["reference"],
                    },
                    ("23505",),
                    constraint="uq91_payment_reference",
                )

                paid = await conn.scalar(
                    text("""
                        SELECT coalesce(sum(amount), 0)
                        FROM public.payment_transactions
                        WHERE restaurant_id = :rid
                          AND bill_id = :bid
                    """),
                    {
                        "rid": rid,
                        "bid": main_bill,
                    },
                )

                assert paid == Decimal("60.00")

                passed("Mixed payment aggregation verified")

                await reject_payment(
                    "Overpayment rejected",
                    {
                        "amount": Decimal("40.01"),
                        "cash_received": Decimal("50.00"),
                    },
                    ("P0001",),
                    message="Overpayment",
                )

                await reject(
                    "Payment update rejected",
                    """
                    UPDATE public.payment_transactions
                    SET amount = amount + 1
                    WHERE id = :id
                    """,
                    {"id": cash["id"]},
                    ("P0001",),
                    message="Payment records are immutable",
                )

                await reject(
                    "Payment deletion rejected",
                    """
                    DELETE FROM public.payment_transactions
                    WHERE id = :id
                    """,
                    {"id": cash["id"]},
                    ("P0001",),
                    message="Payment records are immutable",
                )

                await reject(
                    "Payment ledger truncation rejected",
                    "TRUNCATE TABLE public.payment_transactions, public.payment_refunds",
                    codes=("P0001",),
                    message="Payment ledger cannot be truncated",
                )

                settlement = payment(
                    amount=Decimal("40.00"),
                    cash_received=Decimal("40.00"),
                )

                await conn.execute(
                    text(insert_sql),
                    settlement,
                )

                paid = await conn.scalar(
                    text("""
                        SELECT sum(amount)
                        FROM public.payment_transactions
                        WHERE restaurant_id = :rid
                          AND bill_id = :bid
                    """),
                    {
                        "rid": rid,
                        "bid": main_bill,
                    },
                )

                assert paid == Decimal("100.00")

                passed("Exact invoice settlement accepted")

                await reject_payment(
                    "Payment after full settlement rejected",
                    {
                        "amount": Decimal("0.01"),
                        "cash_received": Decimal("0.01"),
                    },
                    ("P0001",),
                    message="Overpayment",
                )

                count = await conn.scalar(
                    text("""
                        SELECT count(*)
                        FROM public.payment_transactions
                    """)
                )

                assert count == baseline_count + 6

                passed("Six valid temporary payment records verified")

            finally:
                await transaction.rollback()

            passed("Entire financial test transaction rolled back")

        async with engine.connect() as conn:
            async with conn.begin():
                remaining = await conn.scalar(
                    text("""
                        SELECT count(*)
                        FROM public.restaurants
                        WHERE id IN (:rid, :foreign_rid)
                    """),
                    {
                        "rid": rid,
                        "foreign_rid": foreign_rid,
                    },
                )

                assert remaining == 0

                passed("Independent restaurant fixtures rolled back")

        async with engine.connect() as conn:
            async with conn.begin():
                await conn.execute(
                    text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                )

                final = await fingerprint(conn)

                assert final == (
                    baseline_count,
                    baseline_digest,
                ), final

                passed("Historical payment count preserved")
                passed("Historical ledger SHA256 unchanged")

        print("\nDATABASE FINANCIAL SECURITY ACCEPTANCE PASSED")
        print("Functional checks passed:", len(checks))
        print("Historical payment records:", baseline_count)
        print("Persistent test payment records: 0")
        print("Ledger SHA256:", baseline_digest)
        print("Database migrations executed: 0")

    finally:
        await engine.dispose()
