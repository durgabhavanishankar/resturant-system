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
    sqlstate,
)

from app.core.config import get_settings


async def insert_pair(conn, rid, bid, actor, first, second):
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
            VALUES
                (
                    :id1, :rid, :bid, :actor,
                    'cash', 'INR', :a, :a, :key1
                ),
                (
                    :id2, :rid, :bid, :actor,
                    'cash', 'INR', :b, :b, :key2
                )
        """),
        {
            "id1": uuid4(),
            "id2": uuid4(),
            "rid": rid,
            "bid": bid,
            "actor": actor,
            "a": Decimal(first),
            "b": Decimal(second),
            "key1": uuid4().hex,
            "key2": uuid4().hex,
        },
    )


async def balance(conn, rid, bid):
    result = await conn.execute(
        text("""
            SELECT count(*), coalesce(sum(amount), 0)
            FROM public.payment_transactions
            WHERE restaurant_id = :rid
              AND bill_id = :bid
        """),
        {"rid": rid, "bid": bid},
    )

    return result.one()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_payment_multirow_atomicity():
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

    try:
        async with engine.connect() as observer:
            baseline = await fingerprint(observer)

        async with engine.connect() as conn:
            transaction = await conn.begin()

            try:
                actor = uuid4()
                rid = await create_restaurant(conn)
                bid = await create_bill(conn, rid, actor)

                savepoint = await conn.begin_nested()

                try:
                    await insert_pair(
                        conn,
                        rid,
                        bid,
                        actor,
                        "60.00",
                        "60.00",
                    )

                except DBAPIError as error:
                    assert sqlstate(error) == "P0001"
                    assert "Overpayment" in str(error.orig)

                else:
                    raise AssertionError("Multi-row overpayment accepted")

                finally:
                    await savepoint.rollback()

                assert await balance(conn, rid, bid) == (0, Decimal("0.00"))

                print("PASS: Multi-row overpayment rejected without partial insertion")

                await insert_pair(
                    conn,
                    rid,
                    bid,
                    actor,
                    "60.00",
                    "40.00",
                )

                assert await balance(conn, rid, bid) == (2, Decimal("100.00"))

                print("PASS: Multi-row exact settlement accepted")

                savepoint = await conn.begin_nested()

                try:
                    await insert_pair(
                        conn,
                        rid,
                        bid,
                        actor,
                        "0.01",
                        "0.01",
                    )

                except DBAPIError as error:
                    assert sqlstate(error) == "P0001"
                    assert "Overpayment" in str(error.orig)

                else:
                    raise AssertionError("Payment after settlement accepted")

                finally:
                    await savepoint.rollback()

                assert await balance(conn, rid, bid) == (2, Decimal("100.00"))

                print("PASS: Multi-row post-settlement payments rejected")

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

        print("PASS: Historical ledger preserved and all fixtures rolled back")

        print("MULTI-ROW PAYMENT REGRESSION PASSED")

    finally:
        await engine.dispose()
