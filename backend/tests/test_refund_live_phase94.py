import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from test_payment_locking_phase93 import create_bill, create_restaurant, insert_payment

from app.core.config import get_settings


@pytest.mark.integration
@pytest.mark.asyncio
async def test_refund_database_guard():
    if (
        os.getenv("RESTAURANT_LIVE_TESTS") != "1"
        or os.getenv("PHASE71_DISPOSABLE_CONFIRMED") != "1"
    ):
        pytest.skip("Disposable database required")
    engine = create_async_engine(
        get_settings().database_url,
        poolclass=NullPool,
        isolation_level="READ COMMITTED",
    )
    try:
        async with engine.connect() as conn:
            tx = await conn.begin()
            try:
                actor = uuid4()
                rid = await create_restaurant(conn)
                bid = await create_bill(conn, rid, actor)
                await insert_payment(conn, rid, bid, actor, "100")
                tid = (
                    await conn.execute(
                        text(
                            "SELECT id FROM public.payment_transactions WHERE bill_id=:bid"
                        ),
                        {"bid": bid},
                    )
                ).scalar_one()

                async def add(amount):
                    await conn.execute(
                        text(
                            "INSERT INTO public.payment_refunds (id,restaurant_id,payment_id,bill_id,actor_user_id,amount,currency,method,reason,idempotency_key) VALUES (:id,:rid,:tid,:bid,:actor,:amount,'INR','cash','test',:key)"
                        ),
                        {
                            "id": uuid4(),
                            "rid": rid,
                            "tid": tid,
                            "bid": bid,
                            "actor": actor,
                            "amount": amount,
                            "key": uuid4().hex,
                        },
                    )

                await add(60)
                with pytest.raises(DBAPIError):
                    async with conn.begin_nested():
                        await add(41)
                await add(40)
                with pytest.raises(DBAPIError):
                    async with conn.begin_nested():
                        await add(1)
                for sql in (
                    "UPDATE public.payment_refunds SET reason='changed' WHERE payment_id=:tid",
                    "DELETE FROM public.payment_refunds WHERE payment_id=:tid",
                ):
                    with pytest.raises(DBAPIError):
                        async with conn.begin_nested():
                            await conn.execute(text(sql), {"tid": tid})
                assert (
                    await conn.execute(
                        text(
                            "SELECT sum(amount) FROM public.payment_refunds WHERE payment_id=:tid"
                        ),
                        {"tid": tid},
                    )
                ).scalar_one() == 100
            finally:
                await tx.rollback()
    finally:
        await engine.dispose()
