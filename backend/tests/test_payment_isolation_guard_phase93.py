import os
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from test_payment_locking_phase93 import (
    create_bill,
    create_restaurant,
    fingerprint,
    insert_payment,
    sqlstate,
)

from app.core.config import get_settings
from app.db.session import engine as application_engine


async def reject(conn, operation, expected_code, message):
    savepoint = await conn.begin_nested()

    try:
        await operation()

    except DBAPIError as error:
        assert sqlstate(error) == expected_code, (
            sqlstate(error),
            expected_code,
            str(error.orig),
        )

        assert message.lower() in str(error.orig).lower(), (
            message,
            str(error.orig),
        )

    else:
        raise AssertionError(f"Operation unexpectedly accepted: {message}")

    finally:
        await savepoint.rollback()


async def balance(conn, rid, bid):
    result = await conn.execute(
        text("""
            SELECT count(*), coalesce(sum(amount), 0)
            FROM public.payment_transactions
            WHERE restaurant_id = :rid
              AND bill_id = :bid
        """),
        {
            "rid": rid,
            "bid": bid,
        },
    )

    return result.one()


async def database_counts(conn):
    restaurants = await conn.scalar(text("SELECT count(*) FROM public.restaurants"))

    bills = await conn.scalar(text("SELECT count(*) FROM public.bills"))

    return restaurants, bills


@pytest.mark.integration
@pytest.mark.asyncio
async def test_payment_isolation_guard():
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
            initial_counts = await database_counts(observer)

            revision = await observer.scalar(
                text("SELECT version_num FROM alembic_version")
            )

            assert revision == "94af09d1c901"

        passed("Current database revision verified")

        # Verify the actual application's database engine.
        async with application_engine.connect() as conn:
            isolation = await conn.scalar(text("SHOW transaction_isolation"))

            assert isolation == "read committed", isolation

        passed("Application database engine uses READ COMMITTED")

        for isolation in (
            "READ COMMITTED",
            "REPEATABLE READ",
            "SERIALIZABLE",
        ):
            async with engine.connect() as raw:
                conn = await raw.execution_options(isolation_level=isolation)

                transaction = await conn.begin()

                try:
                    await conn.execute(text("SET LOCAL statement_timeout = '30s'"))

                    await conn.execute(text("SET LOCAL lock_timeout = '5s'"))

                    actual = await conn.scalar(text("SHOW transaction_isolation"))

                    assert actual.upper() == isolation

                    passed(f"{isolation}: transaction isolation verified")

                    assert await fingerprint(conn) == baseline

                    passed(f"{isolation}: historical ledger read allowed")

                    actor = uuid4()
                    rid = await create_restaurant(conn)
                    bid = await create_bill(conn, rid, actor)

                    count, total = await balance(conn, rid, bid)

                    assert count == 0
                    assert total == Decimal("0.00")

                    passed(f"{isolation}: invoice balance read allowed")

                    if isolation == "READ COMMITTED":
                        await insert_payment(conn, rid, bid, actor, "60.00")

                        count, total = await balance(conn, rid, bid)

                        assert count == 1
                        assert total == Decimal("60.00")

                        passed("READ COMMITTED: valid partial payment accepted")

                        await reject(
                            conn,
                            lambda: insert_payment(conn, rid, bid, actor, "40.01"),
                            "P0001",
                            "Overpayment",
                        )

                        passed("READ COMMITTED: overpayment rejected")

                        await insert_payment(conn, rid, bid, actor, "40.00")

                        count, total = await balance(conn, rid, bid)

                        assert count == 2
                        assert total == Decimal("100.00")

                        passed("READ COMMITTED: exact settlement accepted")

                        await reject(
                            conn,
                            lambda: insert_payment(conn, rid, bid, actor, "0.01"),
                            "P0001",
                            "Overpayment",
                        )

                        passed("READ COMMITTED: payment after settlement rejected")

                    else:
                        await reject(
                            conn,
                            lambda: insert_payment(conn, rid, bid, actor, "60.00"),
                            "0A000",
                            "Payment insertion requires READ COMMITTED isolation",
                        )

                        passed(f"{isolation}: valid payment safely rejected")

                        await reject(
                            conn,
                            lambda: insert_payment(conn, rid, bid, actor, "140.00"),
                            "0A000",
                            "Payment insertion requires READ COMMITTED isolation",
                        )

                        passed(f"{isolation}: overpayment safely rejected")

                        count, total = await balance(conn, rid, bid)

                        assert count == 0
                        assert total == Decimal("0.00")

                        passed(f"{isolation}: no payment records inserted")

                    payment_id = await conn.scalar(
                        text("""
                            SELECT id
                            FROM public.payment_transactions
                            ORDER BY id
                            LIMIT 1
                        """)
                    )

                    assert payment_id is not None

                    await reject(
                        conn,
                        lambda: conn.execute(
                            text("""
                                UPDATE public.payment_transactions
                                SET amount = amount
                                WHERE id = :id
                            """),
                            {"id": payment_id},
                        ),
                        "P0001",
                        "Payment records are immutable",
                    )

                    passed(f"{isolation}: payment UPDATE rejected")

                    await reject(
                        conn,
                        lambda: conn.execute(
                            text("""
                                DELETE FROM public.payment_transactions
                                WHERE id = :id
                            """),
                            {"id": payment_id},
                        ),
                        "P0001",
                        "Payment records are immutable",
                    )

                    passed(f"{isolation}: payment DELETE rejected")

                    await reject(
                        conn,
                        lambda: conn.execute(
                            text(
                                "TRUNCATE TABLE public.payment_transactions, public.payment_refunds"
                            )
                        ),
                        "P0001",
                        "Payment ledger cannot be truncated",
                    )

                    passed(f"{isolation}: ledger TRUNCATE rejected")

                finally:
                    await transaction.rollback()

            async with engine.connect() as observer:
                assert await fingerprint(observer) == baseline

                assert await database_counts(observer) == initial_counts

            passed(f"{isolation}: complete fixture rollback verified")

        async with engine.connect() as observer:
            final = await fingerprint(observer)

            assert final == baseline

            assert await database_counts(observer) == initial_counts

            overpaid = await observer.scalar(
                text("""
                    SELECT count(*)
                    FROM (
                        SELECT b.id, b.restaurant_id
                        FROM public.bills b
                        JOIN public.payment_transactions p
                          ON p.bill_id = b.id
                         AND p.restaurant_id = b.restaurant_id
                        GROUP BY
                            b.id,
                            b.restaurant_id,
                            b.total
                        HAVING sum(p.amount) > b.total
                    ) violations
                """)
            )

            assert overpaid == 0

        passed("No overpaid invoices exist")

        passed("Historical ledger and database counts fully preserved")

        assert len(checks) == 35, (
            "Unexpected functional check count",
            len(checks),
        )

        print("\n" + "=" * 55)
        print("FINANCIAL ISOLATION GUARD ACCEPTANCE PASSED")
        print("=" * 55)
        print("Functional checks:", len(checks))
        print("Isolation levels tested: 3")
        print("Application isolation: READ COMMITTED")
        print("Unsupported isolation rejection: 0A000")
        print("Historical ledger records:", len(baseline))
        print("Persistent synthetic payments: 0")
        print("Persistent synthetic restaurants: 0")
        print("Persistent synthetic bills: 0")
        print("Overpaid invoices: 0")
        print("Database migrations: 0")

    finally:
        await engine.dispose()
        await application_engine.dispose()
