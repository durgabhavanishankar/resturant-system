import os
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


def sqlstate(error):
    return getattr(error.orig, "sqlstate", None) or getattr(error.orig, "pgcode", None)


async def fingerprint(conn):
    result = await conn.execute(
        text("""
            SELECT
                id::text,
                restaurant_id::text,
                bill_id::text,
                actor_user_id::text,
                method,
                currency,
                amount::text,
                cash_received::text,
                reference,
                idempotency_key,
                extract(epoch FROM created_at)::text
            FROM public.payment_transactions
            ORDER BY id
        """)
    )

    return tuple(tuple(row) for row in result)


async def create_restaurant(conn):
    rid = uuid4()

    await conn.execute(
        text("""
            INSERT INTO public.restaurants (
                id, name, slug, currency, is_active
            )
            VALUES (
                :id, 'Phase 93 Lock Fixture',
                :slug, 'INR', true
            )
        """),
        {
            "id": rid,
            "slug": "p93l-" + rid.hex,
        },
    )

    return rid


async def create_bill(conn, rid, actor):
    bid = uuid4()

    await conn.execute(
        text("""
            INSERT INTO public.bills (
                id, restaurant_id, actor_user_id,
                status, currency, snapshot, total
            )
            VALUES (
                :id, :rid, :actor,
                'draft', 'INR', CAST('{}' AS jsonb), 100
            )
        """),
        {
            "id": bid,
            "rid": rid,
            "actor": actor,
        },
    )

    await conn.execute(
        text("""
            UPDATE public.bills
            SET status = 'finalized',
                invoice_number = :invoice
            WHERE id = :id
              AND restaurant_id = :rid
        """),
        {
            "id": bid,
            "rid": rid,
            "invoice": "L93-" + uuid4().hex[:24],
        },
    )

    return bid


async def insert_payment(conn, rid, bid, actor, amount):
    amount = Decimal(amount)

    await conn.execute(
        text("""
            INSERT INTO public.payment_transactions (
                id,
                restaurant_id,
                bill_id,
                actor_user_id,
                method,
                currency,
                amount,
                cash_received,
                idempotency_key
            )
            VALUES (
                :id,
                :rid,
                :bid,
                :actor,
                'cash',
                'INR',
                :amount,
                :amount,
                :key
            )
        """),
        {
            "id": uuid4(),
            "rid": rid,
            "bid": bid,
            "actor": actor,
            "amount": amount,
            "key": uuid4().hex,
        },
    )


@pytest.mark.integration
@pytest.mark.asyncio
async def test_payment_direct_database_locking():
    if (
        os.getenv("RESTAURANT_LIVE_TESTS") != "1"
        or os.getenv("PHASE71_DISPOSABLE_CONFIRMED") != "1"
    ):
        pytest.skip("Disposable database confirmation required")

    engine = create_async_engine(
        get_settings().database_url,
        poolclass=NullPool,
        isolation_level="READ COMMITTED",
    )

    checks = []

    def passed(message):
        checks.append(message)
        print(f"PASS [{len(checks):03d}]: {message}")

    try:
        async with engine.connect() as observer:
            baseline = await fingerprint(observer)

            revision = await observer.scalar(
                text("SELECT version_num FROM alembic_version")
            )

            assert revision == "94af09d1c901"

        passed("Database revision and ledger baseline verified")

        async with engine.connect() as first:
            async with engine.connect() as second:
                async with first.begin():
                    async with second.begin():
                        await first.execute(text("SET LOCAL statement_timeout = '20s'"))

                        await second.execute(
                            text("SET LOCAL statement_timeout = '20s'")
                        )

                        await second.execute(text("SET LOCAL lock_timeout = '1500ms'"))

                        pid1 = await first.scalar(text("SELECT pg_backend_pid()"))

                        pid2 = await second.scalar(text("SELECT pg_backend_pid()"))

                        assert pid1 != pid2

                        passed("Independent PostgreSQL connections verified")

                        rows = (
                            (
                                await first.execute(
                                    text("""
                                    SELECT id, restaurant_id
                                    FROM public.bills
                                    WHERE status = 'finalized'
                                    ORDER BY restaurant_id, id
                                """)
                                )
                            )
                            .mappings()
                            .all()
                        )

                        main = next(
                            (
                                row
                                for row in rows
                                if sum(
                                    other["restaurant_id"] == row["restaurant_id"]
                                    for other in rows
                                )
                                >= 2
                            ),
                            None,
                        )

                        assert main is not None, (
                            "Two finalized invoices in one tenant required"
                        )

                        foreign = next(
                            (
                                row
                                for row in rows
                                if row["restaurant_id"] != main["restaurant_id"]
                            ),
                            None,
                        )

                        same_tenant = next(
                            (
                                row
                                for row in rows
                                if row["restaurant_id"] == main["restaurant_id"]
                                and row["id"] != main["id"]
                            ),
                            None,
                        )

                        assert foreign is not None
                        assert same_tenant is not None

                        lock_sql = text("""
                            SELECT id
                            FROM public.bills
                            WHERE id = :id
                              AND restaurant_id = :restaurant_id
                            FOR UPDATE
                        """)

                        holder = await first.begin_nested()

                        try:
                            locked = await first.scalar(
                                lock_sql,
                                dict(main),
                            )

                            assert locked == main["id"]

                            savepoint = await second.begin_nested()

                            try:
                                await second.execute(
                                    lock_sql,
                                    dict(main),
                                )

                            except DBAPIError as error:
                                assert sqlstate(error) == "55P03"

                            else:
                                raise AssertionError(
                                    "Same invoice lock unexpectedly acquired"
                                )

                            finally:
                                await savepoint.rollback()

                            passed("Same-invoice lock contention rejected [55P03]")

                            savepoint = await second.begin_nested()

                            try:
                                independent = await second.scalar(
                                    lock_sql,
                                    dict(same_tenant),
                                )

                                assert independent == same_tenant["id"]

                            finally:
                                await savepoint.rollback()

                            passed(
                                "Different invoice in same tenant remains independent"
                            )

                            savepoint = await second.begin_nested()

                            try:
                                independent = await second.scalar(
                                    lock_sql,
                                    dict(foreign),
                                )

                                assert independent == foreign["id"]

                            finally:
                                await savepoint.rollback()

                            passed("Cross-tenant invoice remains independent")

                        finally:
                            await holder.rollback()

                        released = await second.scalar(
                            lock_sql,
                            dict(main),
                        )

                        assert released == main["id"]

                        passed("Invoice lock acquired after holder rollback")

        async with engine.connect() as conn:
            transaction = await conn.begin()

            try:
                await conn.execute(text("SET LOCAL statement_timeout = '30s'"))

                actor = uuid4()
                rid = await create_restaurant(conn)
                bid = await create_bill(conn, rid, actor)

                await insert_payment(conn, rid, bid, actor, "60.00")

                savepoint = await conn.begin_nested()

                try:
                    await insert_payment(conn, rid, bid, actor, "40.01")

                except DBAPIError as error:
                    assert sqlstate(error) == "P0001"
                    assert "Overpayment" in str(error.orig)

                else:
                    raise AssertionError("Overpayment unexpectedly accepted")

                finally:
                    await savepoint.rollback()

                await insert_payment(conn, rid, bid, actor, "40.00")

                result = await conn.execute(
                    text("""
                        SELECT count(*), sum(amount)
                        FROM public.payment_transactions
                        WHERE restaurant_id = :rid
                          AND bill_id = :bid
                    """),
                    {
                        "rid": rid,
                        "bid": bid,
                    },
                )

                count, total = result.one()

                assert count == 2
                assert total == Decimal("100.00")

                passed(
                    "Direct financial trigger rejects overpayment "
                    "and accepts exact settlement"
                )

            finally:
                await transaction.rollback()

        async with engine.connect() as observer:
            assert await fingerprint(observer) == baseline

            remaining = await observer.scalar(
                text("""
                    SELECT count(*)
                    FROM public.restaurants
                    WHERE id = :rid
                """),
                {"rid": rid},
            )

            assert remaining == 0

        passed("Synthetic fixtures rolled back and historical ledger preserved")

        assert len(checks) == 8

        print("\nDIRECT DATABASE LOCKING ACCEPTANCE PASSED")
        print("Functional checks passed:", len(checks))
        print("Independent connections: 2")
        print("Persistent synthetic payment records: 0")
        print("Historical ledger records:", len(baseline))
        print("Database migrations executed: 0")

    finally:
        await engine.dispose()
