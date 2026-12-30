"""Verify production lock compatibility using independent PostgreSQL transactions."""

import os

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_kitchen_extended_phase71 import seed

from app.core.config import get_settings
from app.db.models import Restaurant
from app.repositories.staff_repository import StaffRepository
from app.services.customer_cart import scope

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("checkout_first", [True, False])
async def test_configuration_checkout_lock(checkout_first):
    assert os.getenv("PHASE71_DISPOSABLE_CONFIRMED") == "1"
    assert os.getenv("RESTAURANT_LIVE_TESTS") == "1"
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as conn:
            data = await seed(conn)
            await conn.execute(
                text("UPDATE restaurants SET is_active=true WHERE id=:rid"),
                {"rid": data["a"]},
            )
            table = await conn.scalar(
                text("SELECT id FROM restaurant_tables WHERE restaurant_id=:rid"),
                {"rid": data["a"]},
            )
            await conn.execute(
                text("UPDATE restaurant_tables SET is_active=true WHERE id=:id"),
                {"id": table},
            )
        async with sessions() as first, sessions() as second:
            async with first.begin():
                if checkout_first:
                    assert await scope(first, table_id=table)
                else:
                    assert await StaffRepository(first).restaurant(data["a"], lock=True)
                async with second.begin():
                    await second.execute(text("SET LOCAL lock_timeout = '2s'"))
                    with pytest.raises(DBAPIError) as error:
                        async with second.begin_nested():
                            if checkout_first:
                                await StaffRepository(second).restaurant(
                                    data["a"], lock=True
                                )
                            else:
                                await scope(second, table_id=table)
                    assert error.value.orig.sqlstate == "55P03"
                    assert (
                        await second.scalar(
                            select(Restaurant.id)
                            .where(Restaurant.id == data["b"])
                            .with_for_update(nowait=True)
                        )
                        == data["b"]
                    )
            async with second.begin():
                if checkout_first:
                    assert await StaffRepository(second).restaurant(
                        data["a"], lock=True
                    )
                else:
                    assert await scope(second, table_id=table)
    finally:
        await engine.dispose()
