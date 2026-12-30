import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.db.order_foundation import allocate_order_number


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("RESTAURANT_LIVE_TESTS") != "1", reason="Live database opt-in required"
)
async def test_order_foundation_database():
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            tx = await conn.begin()
            try:
                for name in (
                    "customer_sessions",
                    "carts",
                    "cart_items",
                    "cart_item_addons",
                    "order_item_addons",
                    "order_status_history",
                    "order_counters",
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
                a, b, t, s = [uuid4() for _ in range(4)]
                for rid in (a, b):
                    await conn.execute(
                        text(
                            "INSERT INTO restaurants (id,name,slug,currency) VALUES (:id,'Phase61 test',:slug,'INR')"
                        ),
                        {"id": rid, "slug": "phase61-" + rid.hex},
                    )
                await conn.execute(
                    text(
                        "INSERT INTO restaurant_tables (id,restaurant_id,table_number,capacity,qr_token) VALUES (:id,:rid,1,4,:token)"
                    ),
                    {"id": t, "rid": a, "token": uuid4().hex},
                )
                session_sql = text(
                    "INSERT INTO customer_sessions (id,restaurant_id,table_id,session_token_hash,status,qr_version,expires_at) VALUES (:id,:rid,:tid,:hash,'active',1,now()+interval '1 hour')"
                )
                with pytest.raises(IntegrityError):
                    async with conn.begin_nested():
                        await conn.execute(
                            session_sql, {"id": s, "rid": b, "tid": t, "hash": "a" * 64}
                        )
                await conn.execute(
                    session_sql, {"id": s, "rid": a, "tid": t, "hash": uuid4().hex * 2}
                )
                cart_sql = text(
                    "INSERT INTO carts (id,restaurant_id,table_id,customer_session_id,status,currency,subtotal,expires_at) VALUES (:id,:rid,:tid,:sid,'active','INR',0,now()+interval '1 hour')"
                )
                await conn.execute(
                    cart_sql, {"id": uuid4(), "rid": a, "tid": t, "sid": s}
                )
                with pytest.raises(IntegrityError):
                    async with conn.begin_nested():
                        await conn.execute(
                            cart_sql, {"id": uuid4(), "rid": a, "tid": t, "sid": s}
                        )
                first = await allocate_order_number(conn, a)
                second = await allocate_order_number(conn, a)
                assert first.endswith("-000001") and second.endswith("-000002")
            finally:
                await tx.rollback()
    finally:
        await engine.dispose()
