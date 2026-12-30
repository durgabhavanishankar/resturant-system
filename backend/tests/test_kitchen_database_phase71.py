import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("RESTAURANT_LIVE_TESTS") != "1", reason="Live database opt-in required"
)
async def test_kitchen_database():
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            tx = await conn.begin()
            try:
                for name in (
                    "kitchen_stations",
                    "kitchen_station_assignments",
                    "kitchen_tickets",
                    "kitchen_ticket_items",
                    "kitchen_ticket_events",
                    "kitchen_settings",
                ):
                    assert (
                        await conn.execute(
                            text(
                                "SELECT relrowsecurity FROM pg_class WHERE oid=to_regclass(:name)"
                            ),
                            {"name": "public." + name},
                        )
                    ).scalar_one()
                    for role in ("anon", "authenticated"):
                        for privilege in (
                            "SELECT",
                            "INSERT",
                            "UPDATE",
                            "DELETE",
                            "TRUNCATE",
                            "REFERENCES",
                            "TRIGGER",
                        ):
                            assert not (
                                await conn.execute(
                                    text(
                                        "SELECT has_table_privilege(:role,:name,:privilege)"
                                    ),
                                    {
                                        "role": role,
                                        "name": "public." + name,
                                        "privilege": privilege,
                                    },
                                )
                            ).scalar_one()
                a, b, station = uuid4(), uuid4(), uuid4()
                for rid in (a, b):
                    await conn.execute(
                        text(
                            "INSERT INTO restaurants (id,name,slug,currency) VALUES (:id,'Kitchen test',:slug,'INR')"
                        ),
                        {"id": rid, "slug": "phase71-" + rid.hex},
                    )
                await conn.execute(
                    text(
                        "INSERT INTO kitchen_stations (id,restaurant_id,name) VALUES (:id,:rid,'Main')"
                    ),
                    {"id": station, "rid": a},
                )
                with pytest.raises(IntegrityError):
                    async with conn.begin_nested():
                        await conn.execute(
                            text(
                                "INSERT INTO kitchen_settings (restaurant_id,default_station_id) VALUES (:rid,:station)"
                            ),
                            {"rid": b, "station": station},
                        )
                await conn.execute(
                    text(
                        "INSERT INTO kitchen_settings (restaurant_id,default_station_id) VALUES (:rid,:station)"
                    ),
                    {"rid": a, "station": station},
                )
                with pytest.raises(IntegrityError):
                    async with conn.begin_nested():
                        await conn.execute(
                            text(
                                "UPDATE kitchen_settings SET target_minutes=0 WHERE restaurant_id=:rid"
                            ),
                            {"rid": a},
                        )
            finally:
                await tx.rollback()
    finally:
        await engine.dispose()
