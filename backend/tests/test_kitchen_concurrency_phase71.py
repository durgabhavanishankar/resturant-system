"""Committed concurrency test: disposable database only; discard database afterward."""

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from test_kitchen_extended_phase71 import TICKET, execute, seed

from app.core.config import get_settings

pytestmark = pytest.mark.integration


async def test_concurrent_ticket_creation():
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            data = await seed(conn)
        async with engine.connect() as first, engine.connect() as second:
            winner = await first.begin()
            loser = await second.begin()
            pending = None
            try:
                await execute(first, TICKET, **data)
                await execute(second, "SET LOCAL lock_timeout = '30s'")
                pid = (await execute(second, "SELECT pg_backend_pid()")).scalar_one()
                pending = asyncio.create_task(
                    execute(second, TICKET, **(data | {"k": uuid4()}))
                )
                async with engine.connect() as observer:
                    for _ in range(60):
                        blocked = (
                            await execute(
                                observer,
                                "SELECT cardinality(pg_blocking_pids(:pid)) > 0",
                                pid=pid,
                            )
                        ).scalar_one()
                        if blocked:
                            break
                        assert not pending.done(), "Duplicate insert did not wait"
                        await asyncio.sleep(0.1)
                    else:
                        pytest.fail("No concurrent lock wait observed")
                await winner.commit()
                with pytest.raises(DBAPIError) as error:
                    await asyncio.wait_for(pending, timeout=30)
                assert error.value.orig.sqlstate == "23505"
                await loser.rollback()
                count = await execute(
                    first,
                    "SELECT count(*) FROM kitchen_tickets WHERE restaurant_id=:a AND order_id=:o AND station_id=:s",
                    **data,
                )
                assert count.scalar_one() == 1
            finally:
                if pending is not None and not pending.done():
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)
                if winner.is_active:
                    await winner.rollback()
                if loser.is_active:
                    await loser.rollback()
    finally:
        await engine.dispose()
